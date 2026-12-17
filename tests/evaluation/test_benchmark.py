from __future__ import annotations

import hashlib
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from evaluation.benchmark.config import MODEL_SPECS
from evaluation.benchmark.metrics import (
    date_coverage,
    query_quality_metrics,
    ranking_metrics_by_review_status,
)
from evaluation.benchmark.prompts import (
    F2LLM_QUERY_INSTRUCTION,
    HARRIER_QUERY_INSTRUCTION,
    format_text,
)
from evaluation.benchmark.production_baseline import evaluate, prepare_chunks
from evaluation.benchmark.ranking import rank_candidates
from evaluation.benchmark.retrieval import (
    CalibrationError,
    calibrate_threshold,
    filter_candidates,
    score_articles,
)
from evaluation.benchmark.runner import (
    _markdown_report,
    _ranked_article_details,
    _ranking_phase_metrics,
    _review_provenance_summary,
    _validate_ai_judgment_matrix,
    load_benchmark_data,
    parse_worker_response,
    run_benchmark,
)
from evaluation.benchmark.worker import EmbeddingAdapter


class BenchmarkPromptTests(unittest.TestCase):
    def test_candidate_specific_query_and_document_formats(self) -> None:
        self.assertEqual(
            format_text("nomic", "query", "Q"),
            "search_query: Q",
        )
        self.assertEqual(
            format_text("nomic", "document", "D"),
            "search_document: D",
        )
        self.assertEqual(
            format_text("f2llm", "query", "Q"),
            F2LLM_QUERY_INSTRUCTION + "Q",
        )
        self.assertEqual(format_text("f2llm", "document", "D"), "D")
        self.assertEqual(
            format_text("harrier", "query", "Q"),
            HARRIER_QUERY_INSTRUCTION + "Q",
        )
        self.assertEqual(format_text("harrier", "document", "D"), "D")
        self.assertEqual(format_text("nemotron", "document", "D"), "D")

    def test_unknown_model_role_and_propagated_worker_errors(self) -> None:
        with self.assertRaises(ValueError):
            format_text("nomic", "other", "text")
        with self.assertRaises(ValueError):
            format_text("unknown", "query", "text")
        with self.assertRaisesRegex(RuntimeError, "worker error"):
            parse_worker_response('{"error":"CUDA out of memory"}', "nomic")

    def test_model_metadata_has_revision_precision_and_dimension(self) -> None:
        for model, spec in MODEL_SPECS.items():
            with self.subTest(model=model):
                self.assertTrue(spec["revision"])
                self.assertTrue(spec["precision"])
                self.assertGreater(spec["dimensions"], 0)

    def test_nemotron_worker_shuts_down_vllm_engine_explicitly(self) -> None:
        calls: list[int] = []
        engine_core = SimpleNamespace(
            shutdown=lambda timeout: calls.append(timeout)
        )
        adapter = EmbeddingAdapter.__new__(EmbeddingAdapter)
        adapter.model_name = "nemotron"
        adapter.model = SimpleNamespace(
            llm_engine=SimpleNamespace(engine_core=engine_core)
        )
        adapter.close()
        self.assertEqual(calls, [60])


class ProductionBaselineTests(unittest.TestCase):
    def test_prepares_contextualized_chunks_and_checks_snapshot_hash(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "data").mkdir()
            raw = b'---\ntitle: "Titular"\n---\n\nTexto del articulo.\n'
            (root / "data" / "article.md").write_bytes(raw)
            article = {
                "source_paths": ["article.md"],
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
            with patch("evaluation.benchmark.production_baseline.PROJECT_ROOT", root):
                chunks = prepare_chunks({"article": article})
                self.assertEqual(chunks[0]["article_id"], "article")
                self.assertIn("Titular", chunks[0]["text"])
                with self.assertRaisesRegex(ValueError, "differs from snapshot"):
                    prepare_chunks({"article": {**article, "sha256": "wrong"}})

    def test_scores_evaluation_partition_with_separate_query_and_passage_roles(self) -> None:
        calls = []

        class FakeClient:
            config = SimpleNamespace(model="local", dims=1024, input_format="prefix")

            def embed_texts(self, texts, *, role):
                calls.append((role, list(texts)))
                return [[1.0, 0.0] if text != "other" else [0.0, 1.0] for text in texts]

        data = {
            "snapshot_id": "snapshot",
            "articles": {"a": {}, "b": {}},
            "queries": [{"query_id": "q", "text": "query"}],
            "query_partitions": {"q": "evaluation"},
            "judgments": [
                {"query_id": "q", "article_id": "a", "relevance": 1, "review_status": "ai_reviewed"},
                {"query_id": "q", "article_id": "b", "relevance": 0, "review_status": "ai_reviewed"},
            ],
        }
        chunks = [
            {"article_id": "a", "chunk_id": "a:0", "text": "document"},
            {"article_id": "b", "chunk_id": "b:0", "text": "other"},
        ]
        result = evaluate(data, chunks, FakeClient(), batch_size=1, pause_seconds=0)
        self.assertEqual([call[0] for call in calls], ["passage", "passage", "query"])
        self.assertEqual(result["rankings"]["q"][0]["article_id"], "a")
        self.assertEqual(
            result["metrics"]["ai_reviewed"]["macro_metrics_over_queries_with_relevant_judgments"]["ndcg_at_10"],
            1.0,
        )


class AiOnlyMatrixTests(unittest.TestCase):
    def test_benchmark_loader_reads_only_ai_matrix(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            article_path = root / "data" / "article.md"
            article_path.parent.mkdir()
            article_bytes = b"# Acontecemento\nTexto relevante.\n"
            article_path.write_bytes(article_bytes)
            article_sha256 = hashlib.sha256(article_bytes).hexdigest()
            article_id = f"sha256:{article_sha256}"
            snapshot_id = "sha256:snapshot"
            dataset = root / "evaluation" / "dataset"
            dataset.mkdir(parents=True)
            query = {
                "query_id": "query",
                "event_id": "event",
                "text": "¿Qué ocurrió?",
                "relevance_rubric": "Relevante si explica el acontecimiento.",
            }
            provenance = {
                "assistant": "local",
                "model_version": "model@revision",
                "prompt_version": "v1",
                "prompt_sha256": "abc",
                "snapshot_id": snapshot_id,
                "runtime_version": "runtime@revision",
                "generation_settings": "{}",
                "response_schema_version": "schema-v1",
            }
            query_sha256 = hashlib.sha256(
                json.dumps(
                    {
                        "text": query["text"],
                        "relevance_rubric": query["relevance_rubric"],
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
            matrix = {
                "dataset": "AI-only",
                "snapshot_id": snapshot_id,
                "status": "complete",
                "pair_count": 1,
                "reviewed_pair_count": 1,
                "coverage": 1.0,
                "provenance": provenance,
                "judgments": [
                    {
                        "query_id": "query",
                        "article_id": article_id,
                        "relevance": 0,
                        "approaches": [],
                        "evidence": [],
                        "review_status": "ai_reviewed",
                        "review_provenance": {
                            **provenance,
                            "article_sha256": article_sha256,
                            "query_sha256": query_sha256,
                        },
                    }
                ],
            }
            records = {
                "corpus-snapshot.json": {
                    "snapshot_id": snapshot_id,
                    "articles": [
                        {
                            "id": article_id,
                            "sha256": article_sha256,
                            "source_paths": ["article.md"],
                        }
                    ],
                },
                "events.json": [
                    {
                        "event_id": "event",
                        "title": "Acontecemento",
                        "partition": "evaluation",
                    }
                ],
                "queries.json": [query],
                "approaches.json": [{"approach_id": "context", "label": "contexto"}],
                "judgments-ai.json": matrix,
            }
            with (
                patch("evaluation.benchmark.runner.PROJECT_ROOT", root),
                patch("evaluation.benchmark.runner.DATASET_DIR", dataset),
                patch(
                    "evaluation.benchmark.runner._read_json",
                    side_effect=lambda path: records[path.name],
                ),
                patch("evaluation.benchmark.runner.validate_annotations"),
                patch(
                    "evaluation.benchmark.runner.validate_query_coverage",
                    return_value={"query_count": 1},
                ),
            ):
                data = load_benchmark_data()
                self.assertEqual(data["judgments"], matrix["judgments"])
                self.assertTrue(
                    all(
                        judgment["review_status"] != "human_reviewed"
                        for judgment in data["judgments"]
                    )
                )
                matrix["judgments"][0].update(
                    {
                        "relevance": 1,
                        "approaches": ["context"],
                        "evidence": [
                            {
                                "excerpt": "Texto que no aparece en la fuente.",
                                "rationale": "Justifica la respuesta.",
                            }
                        ],
                    }
                )
                with self.assertRaisesRegex(ValueError, "not verbatim"):
                    load_benchmark_data()

    @staticmethod
    def matrix() -> dict[str, object]:
        return {
            "dataset": "AI-only",
            "snapshot_id": "snapshot",
            "status": "partial",
            "pair_count": 2,
            "reviewed_pair_count": 1,
            "coverage": 0.5,
            "provenance": {
                "assistant": "local",
                "model_version": "model@revision",
                "prompt_version": "v1",
                "prompt_sha256": "abc",
                "snapshot_id": "snapshot",
                "runtime_version": "runtime@revision",
                "generation_settings": "{}",
                "response_schema_version": "schema-v1",
            },
            "judgments": [
                {
                    "query_id": "query",
                    "article_id": "article-a",
                    "review_status": "ai_reviewed",
                },
                {
                    "query_id": "query",
                    "article_id": "article-b",
                    "review_status": "unreviewed",
                },
            ],
        }

    def validate(self, matrix: object):
        return _validate_ai_judgment_matrix(
            matrix,
            snapshot_id="snapshot",
            query_ids=["query"],
            article_ids=["article-a", "article-b"],
        )

    def test_accepts_complete_pair_space_and_reports_partial_coverage(self) -> None:
        judgments, metadata = self.validate(self.matrix())
        self.assertEqual(len(judgments), 2)
        self.assertEqual(metadata["dataset"], "AI-only")
        self.assertEqual(metadata["status"], "partial")
        self.assertEqual(metadata["coverage"], 0.5)

    def test_rejects_human_judgments_and_incomplete_pair_space(self) -> None:
        matrix = self.matrix()
        matrix["judgments"][0]["review_status"] = "human_reviewed"
        with self.assertRaisesRegex(ValueError, "must not contain human"):
            self.validate(matrix)

        matrix = self.matrix()
        matrix["judgments"].pop()
        with self.assertRaisesRegex(ValueError, "every eligible query-article pair"):
            self.validate(matrix)

    def test_rejects_non_ai_dataset_and_wrong_snapshot(self) -> None:
        matrix = self.matrix()
        matrix["dataset"] = "historical"
        with self.assertRaisesRegex(ValueError, "requires the AI-only"):
            self.validate(matrix)

        matrix = self.matrix()
        matrix["snapshot_id"] = "another-snapshot"
        with self.assertRaisesRegex(ValueError, "snapshot does not match"):
            self.validate(matrix)


class RetrievalTests(unittest.TestCase):
    def test_chunk_scores_aggregate_to_one_article_by_maximum(self) -> None:
        ranked = score_articles(
            [1.0, 0.0],
            [
                {"chunk_id": "c1", "article_id": "article"},
                {"chunk_id": "c2", "article_id": "article"},
                {"chunk_id": "c3", "article_id": "other"},
            ],
            [[0.8, 0.6], [1.0, 0.0], [0.0, 1.0]],
        )
        self.assertEqual([item["article_id"] for item in ranked], ["article", "other"])
        self.assertEqual(ranked[0]["score"], 1.0)
        self.assertEqual(ranked[1]["score"], 0.0)

    def test_calibration_uses_only_calibration_partition_labels(self) -> None:
        scores = {
            "calibration": {"positive": 0.8, "negative": 0.3},
            "evaluation": {"article": 0.99},
        }
        judgments = [
            {
                "query_id": "calibration",
                "article_id": "positive",
                "relevance": 1,
                "review_status": "human_reviewed",
            },
            {
                "query_id": "calibration",
                "article_id": "negative",
                "relevance": 0,
                "review_status": "ai_reviewed",
            },
            {
                "query_id": "evaluation",
                "article_id": "article",
                "relevance": 0,
                "review_status": "human_reviewed",
            },
        ]
        result = calibrate_threshold(scores, judgments, {"calibration"})
        self.assertEqual(result["threshold"], 0.8)
        self.assertEqual(result["reviewed_pair_count"], 2)
        self.assertEqual(
            filter_candidates(
                [{"article_id": "a", "score": 0.7}],
                threshold=0.8,
            ),
            [],
        )

    def test_calibration_fails_when_no_relevant_judgment_exists(self) -> None:
        with self.assertRaises(CalibrationError):
            calibrate_threshold(
                {"cal": {"a": 0.3}},
                [
                    {
                        "query_id": "cal",
                        "article_id": "a",
                        "relevance": 0,
                        "review_status": "ai_reviewed",
                    }
                ],
                {"cal"},
            )


class RankingTests(unittest.TestCase):
    @staticmethod
    def article(day: str | None, text: str, precision: str = "day") -> dict[str, object]:
        editorial = (
            {"normalized": day, "precision": precision}
            if day
            else None
        )
        return {
            "dates": {"editorial": editorial},
            "text": text,
        }

    def test_newest_first_then_diversity_then_undated(self) -> None:
        articles = {
            "a-newest": self.article("2026-03-03", "election voter profile turnout"),
            "b-similar": self.article("2026-03-02", "election voter profile turnout"),
            "c-diverse": self.article("2026-03-01", "football final score team"),
            "d-undated": self.article(None, "unique distinct article text"),
        }
        candidates = [
            {"article_id": article_id, "score": 0.9}
            for article_id in ("d-undated", "b-similar", "c-diverse", "a-newest")
        ]
        ranked = rank_candidates(candidates, articles)
        self.assertEqual(
            [item["article_id"] for item in ranked],
            ["a-newest", "c-diverse", "b-similar", "d-undated"],
        )

    def test_same_day_with_different_precision_is_a_deterministic_tie(self) -> None:
        articles = {
            "a": self.article("2026-03-03T22:00:00", "first source story", "minute"),
            "b": self.article("2026-03-03", "second source story", "day"),
        }
        ranked = rank_candidates(
            [{"article_id": "b"}, {"article_id": "a"}],
            articles,
        )
        self.assertEqual([item["article_id"] for item in ranked], ["a", "b"])

    def test_ranking_does_not_accept_or_consult_judgments(self) -> None:
        articles = {"a": self.article("2026-03-03", "article text")}
        self.assertEqual(
            rank_candidates([{"article_id": "a"}], articles)[0]["article_id"],
            "a",
        )


class MetricTests(unittest.TestCase):
    def test_run_id_uses_the_start_time_for_the_output_directory(self) -> None:
        started_at = datetime(2026, 12, 2, 7, 45, 28, tzinfo=timezone.utc)
        run_id = started_at.strftime("%Y%m%dT%H%M%SZ")
        data = {
            "snapshot_id": "snapshot",
            "articles": {},
            "queries": [],
            "judgments": [],
            "query_coverage": {
                "query_count": 0,
                "event_count": 0,
                "calibration_query_count": 0,
                "evaluation_query_count": 0,
                "calibration_event_count": 0,
                "evaluation_event_count": 0,
            },
            "judgment_matrix": {
                "dataset": "AI-only",
                "status": "complete",
                "pair_count": 0,
                "reviewed_pair_count": 0,
                "coverage": 0.0,
                "provenance": {},
            },
            "query_partitions": {},
        }
        with TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir) / run_id
            with (
                patch("evaluation.benchmark.runner.load_benchmark_data", return_value=data),
                patch(
                    "evaluation.benchmark.runner._run_model",
                    return_value={"status": "complete"},
                ),
                patch(
                    "evaluation.benchmark.runner._markdown_report",
                    return_value="",
                ),
            ):
                run = run_benchmark(
                    models=["nomic"],
                    output_dir=output_dir,
                    started_at=started_at,
                )
            self.assertEqual(run["run_id"], output_dir.name)
            self.assertEqual(run["created_at"], started_at.isoformat())
            persisted = json.loads((output_dir / "run.json").read_text())
            self.assertEqual(persisted["run_id"], output_dir.name)

    def test_partial_label_matrix_keeps_overall_benchmark_partial(self) -> None:
        data = {
            "snapshot_id": "snapshot",
            "articles": {},
            "queries": [],
            "judgments": [],
            "query_partitions": {},
            "query_coverage": {
                "query_count": 0,
                "event_count": 0,
                "calibration_query_count": 0,
                "evaluation_query_count": 0,
                "calibration_event_count": 0,
                "evaluation_event_count": 0,
            },
            "judgment_matrix": {
                "dataset": "AI-only",
                "status": "partial",
                "pair_count": 1,
                "reviewed_pair_count": 0,
                "coverage": 0.0,
                "provenance": {},
            },
        }
        with TemporaryDirectory() as temporary_directory:
            with (
                patch("evaluation.benchmark.runner.load_benchmark_data", return_value=data),
                patch(
                    "evaluation.benchmark.runner._ensure_chunks",
                    return_value=[],
                ),
                patch(
                    "evaluation.benchmark.runner._run_model",
                    return_value={"status": "complete"},
                ),
                patch("evaluation.benchmark.runner._markdown_report", return_value=""),
            ):
                run = run_benchmark(
                    models=["nomic", "f2llm", "nemotron", "harrier"],
                    output_dir=Path(temporary_directory),
                )
        self.assertTrue(run["embedding_comparison_complete"])
        self.assertFalse(run["comparison_complete"])
        self.assertEqual(run["status"], "partial")

    def test_metrics_distinguish_similarity_threshold_and_reranking(self) -> None:
        raw_ranking = {
            "q": [
                {"article_id": f"negative-{index}", "score": 0.9 - index / 100}
                for index in range(5)
            ]
            + [{"article_id": "relevant", "score": 0.5}],
            "calibration-q": [{"article_id": "calibration-positive", "score": 1.0}],
        }
        thresholded = {
            "q": [{"article_id": "relevant", "score": 0.5}],
            "calibration-q": [
                {"article_id": "calibration-positive", "score": 1.0}
            ],
        }
        metrics = _ranking_phase_metrics(
            raw_ranking,
            thresholded,
            thresholded,
            [
                {
                    "query_id": "q",
                    "article_id": "relevant",
                    "relevance": 1,
                    "review_status": "human_reviewed",
                },
                {
                    "query_id": "calibration-q",
                    "article_id": "calibration-positive",
                    "relevance": 1,
                    "review_status": "human_reviewed",
                },
            ],
            7,
            {"q": "evaluation", "calibration-q": "calibration"},
        )
        self.assertEqual(
            list(
                metrics["similarity_ranked_all"]["human_reviewed"]["per_query"]
            ),
            ["q"],
        )
        self.assertEqual(
            metrics["similarity_ranked_all"]["human_reviewed"][
                "macro_metrics_over_queries_with_relevant_judgments"
            ]["recall_at_5"],
            0.0,
        )
        self.assertEqual(
            metrics["before_reranking"]["human_reviewed"][
                "macro_metrics_over_queries_with_relevant_judgments"
            ]["recall_at_5"],
            1.0,
        )

    def test_ranked_details_include_source_and_editorial_date(self) -> None:
        details = _ranked_article_details(
            [{"article_id": "a", "score": 0.75}],
            {
                "a": {
                    "source_paths": ["source/article.md"],
                    "sources": ["source"],
                    "dates": {"editorial": {"normalized": "2026-03-01"}},
                }
            },
        )
        self.assertEqual(details[0]["rank"], 1)
        self.assertEqual(details[0]["source_paths"], ["source/article.md"])
        self.assertEqual(
            details[0]["editorial_date"]["normalized"], "2026-03-01"
        )

    def test_review_provenance_summary_reports_available_metadata(self) -> None:
        summary = _review_provenance_summary(
            [
                {
                    "review_status": "ai_reviewed",
                    "review_provenance": {
                        "assistant": "reviewer",
                        "model_version": "not exposed",
                        "prompt_version": "v1",
                        "prompt_sha256": "abc",
                        "snapshot_id": "snapshot",
                    },
                },
                {"review_status": "human_reviewed"},
                {"review_status": "unreviewed"},
            ]
        )
        self.assertEqual(
            summary["counts_by_review_status"]["human_reviewed"][
                "without_provenance"
            ],
            1,
        )
        self.assertEqual(summary["ai_review_runs"][0]["prompt_version"], "v1")

    def test_metrics_keep_review_statuses_and_incomplete_pairs_separate(self) -> None:
        rankings = {"q": ["a", "b", "c", "d", "e", "f"]}
        judgments = [
            {"query_id": "q", "article_id": "a", "relevance": 0, "review_status": "human_reviewed"},
            {"query_id": "q", "article_id": "b", "relevance": 1, "review_status": "human_reviewed"},
            {"query_id": "q", "article_id": "c", "relevance": None, "review_status": "unreviewed"},
            {"query_id": "q", "article_id": "d", "relevance": 1, "review_status": "ai_reviewed"},
            {"query_id": "q", "article_id": "e", "relevance": 0, "review_status": "ai_reviewed"},
            {"query_id": "q", "article_id": "f", "relevance": None, "review_status": "unreviewed"},
        ]
        results = ranking_metrics_by_review_status(
            rankings, judgments, 6, {"q": "evaluation"}
        )
        human = results["human_reviewed"]
        ai = results["ai_reviewed"]
        unreviewed = results["unreviewed"]
        self.assertEqual(human["coverage"], 2 / 6)
        self.assertEqual(ai["coverage"], 2 / 6)
        self.assertEqual(unreviewed["coverage"], 2 / 6)
        self.assertEqual(
            human["macro_metrics_over_queries_with_relevant_judgments"]["mrr"],
            0.5,
        )
        human_metrics = human["macro_metrics_over_queries_with_relevant_judgments"]
        self.assertEqual(human_metrics["recall_at_5"], 1.0)
        self.assertEqual(human_metrics["recall_at_10"], 1.0)
        self.assertAlmostEqual(human_metrics["ndcg_at_10"], 1 / 1.584962500721156)
        self.assertAlmostEqual(
            ai["macro_metrics_over_queries_with_relevant_judgments"]["mrr"],
            0.25,
        )
        ai_metrics = ai["macro_metrics_over_queries_with_relevant_judgments"]
        self.assertEqual(ai_metrics["recall_at_5"], 1.0)
        self.assertEqual(ai_metrics["recall_at_10"], 1.0)
        self.assertAlmostEqual(ai_metrics["ndcg_at_10"], 1 / 2.321928094887362)
        self.assertIsNone(
            unreviewed["macro_metrics_over_queries_with_relevant_judgments"]["mrr"]
        )

    def test_latest_relevant_missing_from_candidates_is_reported(self) -> None:
        articles = {
            "older": {
                "dates": {"editorial": {"normalized": "2026-03-01", "precision": "day"}},
                "sources": ["source-a"],
                "text": "older article",
            },
            "newer": {
                "dates": {"editorial": {"normalized": "2026-03-03", "precision": "day"}},
                "sources": ["source-b"],
                "text": "newer article",
            },
        }
        judgments = [
            {"query_id": "q", "article_id": "older", "relevance": 1, "review_status": "human_reviewed", "approaches": ["a"]},
            {"query_id": "q", "article_id": "newer", "relevance": 1, "review_status": "ai_reviewed", "approaches": ["b"]},
        ]
        result = query_quality_metrics(
            "q", ["older"], ["older"], judgments, articles, set(articles)
        )
        ai = result["by_review_status"]["ai_reviewed"]
        self.assertFalse(ai["latest_relevant_recovered_before_ranking"])
        self.assertFalse(ai["latest_relevant_first_after_ranking"])
        self.assertEqual(ai["latest_relevant_positions_after_ranking"], [])
        self.assertEqual(ai["approach_coverage"]["available"], ["b"])
        self.assertEqual(ai["source_coverage"]["available"], ["source-b"])

    def test_ai_no_answer_requires_complete_ai_review_and_empty_retrieval(self) -> None:
        articles = {
            "a": {"dates": {"editorial": None}, "sources": ["s"], "text": "a"},
            "b": {"dates": {"editorial": None}, "sources": ["s"], "text": "b"},
        }
        complete = [
            {"query_id": "q", "article_id": article_id, "relevance": 0, "review_status": "ai_reviewed", "approaches": []}
            for article_id in articles
        ]
        result = query_quality_metrics("q", [], [], complete, articles, set(articles))
        self.assertTrue(result["ai_reviewed_no_answer"])
        self.assertEqual(
            result["abstention_interpretation"],
            "sin_respuesta_segun_revision_automatica",
        )
        incomplete = query_quality_metrics(
            "q", [], [], complete[:1], articles, set(articles)
        )
        self.assertFalse(incomplete["ai_reviewed_no_answer"])
        self.assertIsNone(incomplete["abstention_interpretation"])

    def test_unknown_editorial_dates_are_counted(self) -> None:
        coverage = date_coverage(
            {
                "known": {
                    "dates": {"editorial": {"normalized": "2026-03-03", "precision": "day"}}
                },
                "unknown": {"dates": {"editorial": None}},
            }
        )
        self.assertEqual(coverage["known_editorial_date_count"], 1)
        self.assertEqual(coverage["unknown_editorial_date_count"], 1)
        self.assertEqual(coverage["unknown_editorial_date_fraction"], 0.5)

    def test_partial_report_keeps_failure_explicit_and_incomplete(self) -> None:
        report = _markdown_report(
            {
                "run_id": "test-run",
                "snapshot_id": "snapshot",
                "comparison_complete": False,
                "embedding_comparison_complete": False,
                "status": "partial",
                "article_count": 1,
                "query_count": 0,
                "query_coverage": {
                    "calibration_query_count": 0,
                    "calibration_event_count": 0,
                    "evaluation_query_count": 0,
                    "evaluation_event_count": 0,
                },
                "judgment_matrix": {
                    "status": "partial",
                    "reviewed_pair_count": 1,
                    "pair_count": 2,
                    "coverage": 0.5,
                    "provenance": {
                        "model_version": "model@revision",
                        "prompt_version": "v1",
                        "prompt_sha256": "abc",
                    },
                },
                "review_provenance": {
                    "counts_by_review_status": {
                        status: {
                            "judgment_count": 0,
                            "with_provenance": 0,
                            "without_provenance": 0,
                        }
                        for status in ("human_reviewed", "ai_reviewed", "unreviewed")
                    },
                    "ai_review_runs": [],
                },
                "models": {
                    "nomic": {
                        "status": "failed",
                        "error": "CUDA out of memory",
                    }
                },
            }
        )
        self.assertIn("Comparación completa: **no**", report)
        self.assertIn("Matriz AI-only: `partial`; 1/2 parejas revisadas (50.0%).", report)
        self.assertIn("0 / 0 en calibración; 0 / 0 en evaluación.", report)
        self.assertIn("instrucción `v1`", report)
        self.assertIn("CUDA out of memory", report)


if __name__ == "__main__":
    unittest.main()
