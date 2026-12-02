import hashlib
import json
import unittest
from pathlib import Path

from evaluation.dataset.annotations import (
    AnnotationValidationError,
    complete_judgment_matrix,
    reviewed_judgments_from_proposals,
    validate_annotations,
    validate_query_coverage,
    validate_proposals,
)


class AnnotationValidationTests(unittest.TestCase):
    @staticmethod
    def query_coverage_fixture() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
        events = [
            {
                "event_id": f"event-{index}",
                "title": f"Event {index}",
                "partition": "calibration" if index < 5 else "evaluation",
            }
            for index in range(15)
        ]
        queries = [
            {
                "query_id": f"query-{index}",
                "event_id": f"event-{index}",
                "text": f"Question {index}",
                "relevance_rubric": f"Expected result {index}",
            }
            for index in range(15)
        ]
        return events, queries

    def test_query_coverage_enforces_minima_and_reports_independent_events(self) -> None:
        events, queries = self.query_coverage_fixture()

        coverage = validate_query_coverage(events=events, queries=queries)

        self.assertEqual(
            coverage,
            {
                "query_count": 15,
                "event_count": 15,
                "calibration_query_count": 5,
                "evaluation_query_count": 10,
                "calibration_event_count": 5,
                "evaluation_event_count": 10,
            },
        )

    def test_query_coverage_rejects_missing_partition_counts_or_rubric(self) -> None:
        events, queries = self.query_coverage_fixture()
        queries.pop()
        queries[0].pop("relevance_rubric")

        with self.assertRaises(AnnotationValidationError) as raised:
            validate_query_coverage(events=events, queries=queries)

        errors = "\n".join(raised.exception.errors)
        self.assertIn("at least 15 queries", errors)
        self.assertIn("at least ten evaluation queries", errors)
        self.assertIn("expected_answer or relevance_rubric", errors)

    def test_query_coverage_rejects_event_split_across_partitions(self) -> None:
        events, queries = self.query_coverage_fixture()
        events.append(
            {
                "event_id": "event-0",
                "title": "Duplicate event in evaluation",
                "partition": "evaluation",
            }
        )
        queries[5]["event_id"] = "event-0"

        with self.assertRaises(AnnotationValidationError) as raised:
            validate_query_coverage(events=events, queries=queries)

        self.assertIn(
            "Event event-0 must belong to exactly one partition",
            str(raised.exception),
        )

    def test_repository_query_set_meets_expansion_requirements(self) -> None:
        root = Path(__file__).resolve().parents[2]
        dataset = root / "evaluation" / "dataset"
        events = json.loads((dataset / "events.json").read_text(encoding="utf-8"))
        queries = json.loads((dataset / "queries.json").read_text(encoding="utf-8"))

        coverage = validate_query_coverage(events=events, queries=queries)

        self.assertEqual(coverage["query_count"], 15)
        self.assertEqual(coverage["event_count"], 15)
        self.assertEqual(coverage["calibration_query_count"], 5)
        self.assertEqual(coverage["evaluation_query_count"], 10)

    def test_additional_reviews_have_evidence_and_match_judgments(self) -> None:
        root = Path(__file__).resolve().parents[2]
        dataset = root / "evaluation" / "dataset"
        snapshot = json.loads((dataset / "corpus-snapshot.json").read_text())
        batch = json.loads((dataset / "additional-reviews.json").read_text())
        judgments = json.loads((dataset / "judgments.json").read_text())
        articles = {article["id"]: article for article in snapshot["articles"]}
        by_pair = {(j["query_id"], j["article_id"]): j for j in judgments}
        seen = set()
        for review in batch["reviews"]:
            pair = (review["query_id"], review["article_id"])
            with self.subTest(pair=pair):
                self.assertNotIn(pair, seen)
                seen.add(pair)
                judgment = by_pair[pair]
                ai_review = review["ai_review"]
                provenance = ai_review.get("review_provenance", batch["review_provenance"])
                self.assertEqual(provenance["snapshot_id"], snapshot["snapshot_id"])
                self.assertEqual(
                    provenance["prompt_sha256"],
                    hashlib.sha256(provenance["prompt_text"].encode("utf-8")).hexdigest(),
                )
                self.assertEqual(judgment["review_status"], "ai_reviewed")
                self.assertEqual(judgment["relevance"], ai_review["relevance"])
                self.assertEqual(judgment["approaches"], ai_review["approaches"])
                self.assertEqual(ai_review["reviewer"], provenance["assistant"])
                self.assertEqual(
                    judgment["review_provenance"],
                    {key: value for key, value in provenance.items() if key != "prompt_text"},
                )
                self.assertTrue(ai_review["rationale"].strip())
                self.assertTrue(ai_review["evidence"])
                for evidence in ai_review["evidence"]:
                    self.assertIn(evidence["source_path"], articles[pair[1]]["source_paths"])
                    source = (root / "data" / evidence["source_path"]).read_text(
                        encoding="utf-8"
                    )
                    self.assertTrue(evidence["excerpt"].strip())
                    self.assertIn(evidence["excerpt"], source)
        proposals = json.loads((dataset / "proposals.json").read_text())
        proposal_pairs = {
            (proposal["query_id"], proposal["article_id"])
            for proposal in proposals["proposals"]
            if proposal.get("ai_review") is not None
            and proposal.get("human_review") is None
        }
        self.assertFalse(seen & proposal_pairs)
        self.assertEqual(
            seen | proposal_pairs,
            {
                (judgment["query_id"], judgment["article_id"])
                for judgment in judgments
                if judgment["review_status"] == "ai_reviewed"
            },
        )

    def test_dataset_ai_evidence_is_verbatim_and_belongs_to_article(self) -> None:
        root = Path(__file__).resolve().parents[2]
        dataset = root / "evaluation" / "dataset"
        snapshot = json.loads((dataset / "corpus-snapshot.json").read_text())
        proposals = json.loads((dataset / "proposals.json").read_text())
        articles = {article["id"]: article for article in snapshot["articles"]}

        for proposal in proposals["proposals"]:
            review = proposal.get("ai_review")
            if review is None:
                continue
            article = articles[proposal["article_id"]]
            for evidence in review["evidence"]:
                with self.subTest(
                    query=proposal["query_id"],
                    article=proposal["article_id"],
                    source=evidence["source_path"],
                ):
                    self.assertIn(evidence["source_path"], article["source_paths"])
                    source = (root / "data" / evidence["source_path"]).read_text(
                        encoding="utf-8"
                    )
                    self.assertIn(evidence["excerpt"], source)

    def test_distinguishes_unreviewed_from_reviewed_non_relevant(self) -> None:
        validate_annotations(
            events=[
                {
                    "event_id": "event-1",
                    "title": "Event",
                    "partition": "calibration",
                }
            ],
            queries=[
                {"query_id": "query-1", "event_id": "event-1", "text": "Question"}
            ],
            approaches=[{"approach_id": "policy", "label": "Policy"}],
            judgments=[
                {
                    "query_id": "query-1",
                    "article_id": "article-1",
                    "relevance": None,
                    "approaches": [],
                    "review_status": "unreviewed",
                },
                {
                    "query_id": "query-1",
                    "article_id": "article-2",
                    "relevance": 0,
                    "approaches": [],
                    "review_status": "human_reviewed",
                },
                {
                    "query_id": "query-1",
                    "article_id": "article-3",
                    "relevance": 1,
                    "approaches": ["policy"],
                    "review_status": "ai_reviewed",
                    "review_provenance": {
                        "assistant": "Copilot SDK in VS Code",
                        "model_version": "not exposed",
                        "prompt_version": "fulltext-review-v1",
                        "prompt_sha256": "abc123",
                        "snapshot_id": "sha256:snapshot",
                    },
                },
            ],
            article_ids=["article-1", "article-2", "article-3"],
        )

    def test_rejects_duplicate_records_and_unknown_references(self) -> None:
        with self.assertRaises(AnnotationValidationError) as raised:
            validate_annotations(
                events=[
                    {
                        "event_id": "event-1",
                        "title": "First",
                        "partition": "calibration",
                    },
                    {
                        "event_id": "event-1",
                        "title": "Duplicate",
                        "partition": "evaluation",
                    },
                ],
                queries=[
                    {"query_id": "query-1", "event_id": "missing", "text": "Question"}
                ],
                approaches=[],
                judgments=[
                    {
                        "query_id": "query-1",
                        "article_id": "missing-article",
                        "relevance": 0,
                        "approaches": [],
                        "review_status": "human_reviewed",
                    },
                    {
                        "query_id": "query-1",
                        "article_id": "missing-article",
                        "relevance": 0,
                        "approaches": [],
                        "review_status": "human_reviewed",
                    },
                ],
                article_ids=["article-1"],
            )

        errors = "\n".join(raised.exception.errors)
        self.assertIn("Duplicate event_id", errors)
        self.assertIn("unknown event", errors)
        self.assertIn("unknown article", errors)
        self.assertIn("Duplicate judgment", errors)

    def test_rejects_invalid_review_state_and_missing_relevant_approach(self) -> None:
        with self.assertRaises(AnnotationValidationError) as raised:
            validate_annotations(
                events=[
                    {
                        "event_id": "event-1",
                        "title": "Event",
                        "partition": "evaluation",
                    }
                ],
                queries=[
                    {"query_id": "query-1", "event_id": "event-1", "text": "Question"}
                ],
                approaches=[],
                judgments=[
                    {
                        "query_id": "query-1",
                        "article_id": "article-1",
                        "relevance": 0,
                        "approaches": [],
                        "review_status": "unreviewed",
                    },
                    {
                        "query_id": "query-1",
                        "article_id": "article-2",
                        "relevance": 1,
                        "approaches": [],
                        "review_status": "human_reviewed",
                    },
                ],
                article_ids=["article-1", "article-2"],
            )

        errors = "\n".join(raised.exception.errors)
        self.assertIn("Unreviewed judgment", errors)
        self.assertIn("at least one approach", errors)

    def test_completes_unreviewed_pairs_without_marking_them_non_relevant(self) -> None:
        matrix = complete_judgment_matrix(
            query_ids=["query-1"],
            article_ids=["article-1", "article-2"],
            judgments=[
                {
                    "query_id": "query-1",
                    "article_id": "article-1",
                    "relevance": 0,
                    "approaches": [],
                    "review_status": "human_reviewed",
                }
            ],
        )

        self.assertEqual(len(matrix), 2)
        unreviewed = next(
            judgment for judgment in matrix if judgment["article_id"] == "article-2"
        )
        self.assertIsNone(unreviewed["relevance"])
        self.assertEqual(unreviewed["review_status"], "unreviewed")

    def test_keeps_pending_proposals_separate_until_review(self) -> None:
        provenance = {
            "assistant": "Copilot SDK in VS Code",
            "model_version": "not_exposed_by_runtime",
            "prompt_version": "gold-proposal-2026-11-v1",
            "prompt_sha256": "abc123",
            "snapshot_id": "sha256:snapshot",
        }
        proposals = [
            {
                "query_id": "query-1",
                "article_id": "article-1",
                "proposed_relevance": 1,
                "proposed_approaches": ["policy"],
                "evidence": [
                    {
                        "source_path": "source/article.md",
                        "excerpt": "Evidence from the article.",
                        "rationale": "It directly answers the query.",
                    }
                ],
                "human_review": None,
            }
        ]
        validate_proposals(
            provenance=provenance,
            proposals=proposals,
            queries=[
                {"query_id": "query-1", "event_id": "event-1", "text": "Question"}
            ],
            approaches=[{"approach_id": "policy", "label": "Policy"}],
            article_ids=["article-1"],
        )

        self.assertEqual(reviewed_judgments_from_proposals(proposals), [])

    def test_promotes_explicit_human_correction_as_human_reviewed(self) -> None:
        proposals = [
            {
                "query_id": "query-1",
                "article_id": "article-1",
                "proposed_relevance": 1,
                "proposed_approaches": ["policy"],
                "evidence": [],
                "human_review": {
                    "decision": "correct",
                    "reviewer": "human",
                    "relevance": 0,
                    "approaches": [],
                },
            }
        ]

        self.assertEqual(
            reviewed_judgments_from_proposals(proposals),
            [
                {
                    "query_id": "query-1",
                    "article_id": "article-1",
                    "relevance": 0,
                    "approaches": [],
                    "review_status": "human_reviewed",
                }
            ],
        )

    def test_promotes_ai_review_with_evidence_and_provenance(self) -> None:
        provenance = {
            "assistant": "Copilot SDK in VS Code",
            "model_version": "not exposed",
            "prompt_version": "fulltext-review-v1",
            "prompt_sha256": "abc123",
            "snapshot_id": "sha256:snapshot",
        }
        proposal = {
            "query_id": "query-1",
            "article_id": "article-1",
            "proposed_relevance": 0,
            "proposed_approaches": [],
            "evidence": [
                {
                    "source_path": "source/article.md",
                    "excerpt": "Title only",
                    "rationale": "Initial screening.",
                }
            ],
            "human_review": None,
            "ai_review": {
                "decision": "correct",
                "reviewer": "Copilot SDK in VS Code",
                "relevance": 1,
                "approaches": ["policy"],
                "evidence": [
                    {
                        "source_path": "source/article.md",
                        "excerpt": "Full-text evidence.",
                    }
                ],
                "rationale": "The article directly answers the query.",
            },
        }
        validate_proposals(
            provenance={
                "assistant": "Copilot SDK in VS Code",
                "model_version": "not exposed",
                "prompt_version": "proposal-v1",
                "prompt_sha256": "def456",
                "snapshot_id": "sha256:snapshot",
            },
            review_provenance=provenance,
            proposals=[proposal],
            queries=[
                {"query_id": "query-1", "event_id": "event-1", "text": "Question"}
            ],
            approaches=[{"approach_id": "policy", "label": "Policy"}],
            article_ids=["article-1"],
        )

        self.assertEqual(
            reviewed_judgments_from_proposals(
                [proposal],
                review_provenance=provenance,
            ),
            [
                {
                    "query_id": "query-1",
                    "article_id": "article-1",
                    "relevance": 1,
                    "approaches": ["policy"],
                    "review_status": "ai_reviewed",
                    "review_provenance": provenance,
                }
            ],
        )

    def test_rejects_ai_review_without_review_provenance(self) -> None:
        with self.assertRaises(AnnotationValidationError) as raised:
            validate_annotations(
                events=[
                    {
                        "event_id": "event-1",
                        "title": "Event",
                        "partition": "evaluation",
                    }
                ],
                queries=[
                    {"query_id": "query-1", "event_id": "event-1", "text": "Question"}
                ],
                approaches=[{"approach_id": "policy", "label": "Policy"}],
                judgments=[
                    {
                        "query_id": "query-1",
                        "article_id": "article-1",
                        "relevance": 1,
                        "approaches": ["policy"],
                        "review_status": "ai_reviewed",
                    }
                ],
                article_ids=["article-1"],
            )

        self.assertIn("provenance must be an object", str(raised.exception))

    def test_rejects_pending_proposal_without_provenance_or_evidence(self) -> None:
        with self.assertRaises(AnnotationValidationError) as raised:
            validate_proposals(
                provenance={},
                proposals=[
                    {
                        "query_id": "query-1",
                        "article_id": "article-1",
                        "proposed_relevance": 0,
                        "proposed_approaches": [],
                        "evidence": [],
                        "human_review": None,
                    }
                ],
                queries=[
                    {"query_id": "query-1", "event_id": "event-1", "text": "Question"}
                ],
                approaches=[],
                article_ids=["article-1"],
            )

        errors = "\n".join(raised.exception.errors)
        self.assertIn("Proposal provenance prompt_version", errors)
        self.assertIn("must include evidence", errors)


if __name__ == "__main__":
    unittest.main()
