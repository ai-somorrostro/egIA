from __future__ import annotations

import unittest

from evaluation.dataset.prepare_training_data import build_triplets


class PrepareTrainingDataTests(unittest.TestCase):
    def test_builds_partition_local_triplets_using_passage_references(self) -> None:
        review = {
            "articles": [
                {"article_id": "train-a", "event_id": "event-train", "partition": "train"},
                {"article_id": "train-b", "event_id": "event-train", "partition": "train"},
                {"article_id": "train-n", "event_id": "other-train", "partition": "train"},
                {"article_id": "val-a", "event_id": "event-val", "partition": "validation"},
                {"article_id": "val-b", "event_id": "event-val", "partition": "validation"},
                {"article_id": "val-n", "event_id": "other-val", "partition": "validation"},
            ],
        }
        annotations = {
            "inventory_records_sha256": "inventory-hash",
            "event_groups": [
                {
                    "event_id": "event-train",
                    "partition": "train",
                    "article_ids": ["train-a", "train-b"],
                    "evidence": "Shared event evidence.",
                },
                {
                    "event_id": "event-val",
                    "partition": "validation",
                    "article_ids": ["val-a", "val-b"],
                    "evidence": "Validation event evidence.",
                },
            ],
            "triplet_negative_pools": {
                "train": {"article_ids": ["train-n"], "evidence": "Train distractor."},
                "validation": {"article_ids": ["val-n"], "evidence": "Validation distractor."},
            },
        }
        passages = [
            {"article_id": article_id, "chunk_id": f"{article_id}:0", "partition": partition}
            for article_id, partition in (
                ("train-a", "train"),
                ("train-b", "train"),
                ("train-n", "train"),
                ("val-a", "validation"),
                ("val-b", "validation"),
                ("val-n", "validation"),
            )
        ]
        titles = {
            article_id: {"title": f"Title {article_id}"}
            for article_id in ("train-a", "train-b", "train-n", "val-a", "val-b", "val-n")
        }

        dataset = build_triplets(annotations, review, passages, titles)

        self.assertEqual(dataset["counts_by_partition"], {"train": 2, "validation": 2})
        self.assertEqual(dataset["status"], "candidate_only_not_training_ready")
        self.assertTrue(all(pair["positive_passage_chunk_id"] for pair in dataset["pairs"]))
        for pair in dataset["pairs"]:
            self.assertEqual(pair["partition"], "train" if pair["query_id"].startswith("train") else "validation")
            self.assertEqual(pair["reviewer"], "assistant (AI candidate; not human-confirmed)")
            self.assertEqual(pair["label_status"], "assistant_candidate_not_human_confirmed")

    def test_rejects_negative_from_another_partition(self) -> None:
        annotations = {
            "inventory_records_sha256": "inventory-hash",
            "event_groups": [{
                "event_id": "event-train",
                "partition": "train",
                "article_ids": ["train-a", "train-b"],
                "evidence": "Evidence.",
            }],
            "triplet_negative_pools": {
                "train": {"article_ids": ["val-n"], "evidence": "Wrong partition."},
            },
        }
        review = {
            "articles": [
                {"article_id": "train-a", "event_id": "event-train", "partition": "train"},
                {"article_id": "train-b", "event_id": "event-train", "partition": "train"},
                {"article_id": "val-n", "event_id": "other-val", "partition": "validation"},
            ],
        }
        passages = [
            {"article_id": article_id, "chunk_id": f"{article_id}:0", "partition": partition}
            for article_id, partition in (("train-a", "train"), ("train-b", "train"), ("val-n", "validation"))
        ]
        titles = {article_id: {"title": article_id} for article_id in ("train-a", "train-b", "val-n")}

        with self.assertRaisesRegex(ValueError, "Negative does not match"):
            build_triplets(annotations, review, passages, titles)

    def test_test_groups_are_not_used_to_generate_training_triplets(self) -> None:
        annotations = {
            "inventory_records_sha256": "hash",
            "event_groups": [
                {"event_id": "test-event", "partition": "test", "article_ids": ["a", "b"]}
            ],
            "triplet_negative_pools": {},
        }
        result = build_triplets(annotations, {"articles": []}, [], {})
        self.assertEqual(result["pairs"], [])


if __name__ == "__main__":
    unittest.main()
