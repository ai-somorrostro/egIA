from __future__ import annotations

import hashlib
import unittest

from evaluation.benchmark.compare_finetuned import evaluate_vectors, validation_dataset


class CompareFinetunedTests(unittest.TestCase):
    def test_ranking_excludes_source_and_keeps_unjudged_in_positions(self) -> None:
        queries = {"q": {"text": "query", "article_id": "source"}}
        chunks = [
            {"article_id": name, "chunk_id": name}
            for name in ("source", "unjudged", "positive", "negative")
        ]
        judgments = [
            {"query_id": "q", "article_id": "positive", "relevance": 1, "review_status": "ai_reviewed"},
            {"query_id": "q", "article_id": "negative", "relevance": 0, "review_status": "ai_reviewed"},
        ]
        result = evaluate_vectors(
            queries, chunks, judgments, {"q": [1.0, 0.0]},
            [[1.0, 0.0], [1.0, 0.0], [0.8, 0.6], [0.0, 1.0]],
        )
        self.assertEqual(result["ranked_article_ids"]["q"], ["unjudged", "positive", "negative"])
        self.assertEqual(result["known_relevant_metrics"]["mrr"], 0.5)
        self.assertAlmostEqual(result["judgment_coverage"], 2 / 3)
        self.assertEqual(result["top10_judged"], 2)

    def test_validation_corpus_hashes_all_chunks_and_ignores_test(self) -> None:
        def chunk(article_id: str, partition: str) -> dict:
            text = f"text-{article_id}"
            return {
                "article_id": article_id, "chunk_id": article_id, "partition": partition,
                "text": text, "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
            }

        passages = {"passages": [chunk(x, "validation") for x in ("q", "p", "n")] + [chunk("test", "test")]}
        pair = {
            "partition": "validation", "query_id": "q", "query_text": "text",
            "query_article_id": "q", "positive_article_id": "p", "negative_article_id": "n",
        }
        queries, chunks, judgments = validation_dataset({"pairs": [pair, pair]}, passages)
        self.assertEqual(len(queries), 1)
        self.assertEqual(len(chunks), 3)
        self.assertEqual(len(judgments), 2)
        passages["passages"][0]["text"] = "modified"
        with self.assertRaisesRegex(ValueError, "Corrupt validation chunk"):
            validation_dataset({"pairs": [pair]}, passages)

    def test_additional_source_question_includes_target_and_counts_coverage(self) -> None:
        def chunk(name: str) -> dict:
            text = f"text-{name}"
            return {"article_id": name, "chunk_id": name, "partition": "validation",
                    "text": text, "text_sha256": hashlib.sha256(text.encode()).hexdigest()}

        passages = {"passages": [chunk(x) for x in ("q", "p", "n")]}
        pair = {"partition": "validation", "query_id": "q", "query_text": "text",
                "query_article_id": "q", "positive_article_id": "p", "negative_article_id": "n"}
        extra = {
            "schema_version": 1, "inventory_records_sha256": "hash",
            "queries": [{"query_id": "extra", "query_text": "question",
                         "positive_article_id": "n", "evidence_chunk_id": "n",
                         "evidence_text_sha256": passages["passages"][2]["text_sha256"],
                         "evidence": "candidate evidence",
                         "label_status": "assistant_candidate_not_human_confirmed"}],
        }
        queries, chunks, judgments = validation_dataset(
            {"inventory_records_sha256": "hash", "pairs": [pair]}, passages, extra,
        )
        result = evaluate_vectors(queries, chunks, judgments, {"q": [1., 0.], "extra": [0., 1.]},
                                  [[1., 0.], [0.8, 0.6], [0., 1.]])
        self.assertIn("n", result["ranked_article_ids"]["extra"])
        self.assertEqual(result["judgment_coverage"], 3 / 5)
        self.assertEqual(result["metrics_by_query_type"]["source_article_question"]["mrr"], 1.)
        extra["queries"][0]["evidence_text_sha256"] = "changed"
        with self.assertRaisesRegex(ValueError, "Invalid additional query"):
            validation_dataset({"inventory_records_sha256": "hash", "pairs": [pair]}, passages, extra)


if __name__ == "__main__":
    unittest.main()
