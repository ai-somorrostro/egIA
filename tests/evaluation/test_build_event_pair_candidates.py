from __future__ import annotations

import copy
import hashlib
import unittest

from evaluation.dataset.build_event_pair_candidates import build_candidates
from evaluation.dataset.postgres_candidates import canonical_bytes, inventory_counts


class EventPairCandidatesTests(unittest.TestCase):
    def setUp(self) -> None:
        rows = [
            {
                "article_id": f"id-{i}",
                "media": "synthetic",
                "language": "es",
                "quality_flags": [],
            }
            for i in range(4)
        ]
        self.inventory = {
            "status": "unreviewed_not_authorized_for_training",
            "records_sha256": hashlib.sha256(canonical_bytes(rows)).hexdigest(),
            "counts": inventory_counts(rows),
            "articles": rows,
        }
        self.annotations = {
            "schema_version": 1,
            "inventory_records_sha256": self.inventory["records_sha256"],
            "event_groups": [{
                "event_id": "event-0",
                "article_ids": ["id-0", "id-1"],
                "evidence": "synthetic evidence",
            }],
            "negative_pairs": [{
                "article_ids": ["id-2", "id-3"],
                "evidence": "synthetic evidence",
            }],
        }

    def test_builds_candidates_but_does_not_assign_unknown_events(self) -> None:
        result = build_candidates(self.inventory, self.annotations)
        self.assertEqual(result["unassigned_article_ids"], ["id-2", "id-3"])
        self.assertEqual(len(result["same_article_weak_pairs"]), 4)
        self.assertEqual(len(result["same_event_pair_candidates"]), 2)
        self.assertEqual(len(result["negative_pair_candidates"]), 1)
        self.assertEqual(result["status"], "candidates_not_training_ready")
        self.assertFalse(result["training_ready"])

    def test_rejects_mismatched_inventory_and_duplicate_group_member(self) -> None:
        annotations = copy.deepcopy(self.annotations)
        annotations["inventory_records_sha256"] = "wrong"
        with self.assertRaisesRegex(ValueError, "do not match"):
            build_candidates(self.inventory, annotations)
        annotations = copy.deepcopy(self.annotations)
        annotations["event_groups"].append({
            "event_id": "event-1",
            "article_ids": ["id-0", "id-2"],
            "evidence": "synthetic",
        })
        with self.assertRaisesRegex(ValueError, "repeated grouped article"):
            build_candidates(self.inventory, annotations)

    def test_records_singletons_and_exclusions_without_making_pairs(self) -> None:
        annotations = copy.deepcopy(self.annotations)
        annotations["event_singletons"] = [{
            "article_id": "id-2",
            "event_id": "evento-id-2",
            "evidence": "synthetic singleton evidence",
            "partition": "train",
        }]
        annotations["excluded_articles"] = [{
            "article_id": "id-3",
            "reason": "synthetic exclusion reason",
        }]

        result = build_candidates(self.inventory, annotations)

        self.assertEqual(result["unassigned_article_ids"], [])
        self.assertEqual(result["excluded_article_ids"], ["id-3"])
        self.assertEqual(len(result["event_singleton_assignments"]), 1)
        self.assertEqual(len(result["same_event_pair_candidates"]), 2)

    def test_propagates_partition_to_pair_candidates(self) -> None:
        annotations = copy.deepcopy(self.annotations)
        annotations["event_groups"][0]["partition"] = "train"
        annotations["event_singletons"] = [
            {
                "article_id": article_id,
                "event_id": f"evento-{article_id}",
                "evidence": "synthetic singleton evidence",
                "partition": "train",
            }
            for article_id in ("id-2", "id-3")
        ]
        annotations["negative_pairs"][0]["partition"] = "train"

        result = build_candidates(self.inventory, annotations)

        self.assertTrue(all(
            pair["partition"] == "train"
            for pair in result["same_event_pair_candidates"]
        ))
        self.assertEqual(result["same_event_pair_counts_by_partition"], {"train": 2})
        self.assertEqual(result["negative_pair_counts_by_partition"], {"train": 1})

    def test_propagates_test_partition_to_event_candidates(self) -> None:
        annotations = copy.deepcopy(self.annotations)
        annotations["event_groups"][0]["partition"] = "test"
        result = build_candidates(self.inventory, annotations)
        self.assertEqual(result["same_event_pair_counts_by_partition"], {"test": 2})

    def test_rejects_negative_pair_with_mismatched_partition(self) -> None:
        annotations = copy.deepcopy(self.annotations)
        annotations["event_singletons"] = [
            {
                "article_id": article_id,
                "event_id": f"evento-{article_id}",
                "evidence": "synthetic singleton evidence",
                "partition": "train" if article_id == "id-2" else "validation",
            }
            for article_id in ("id-2", "id-3")
        ]
        annotations["negative_pairs"][0]["partition"] = "train"

        with self.assertRaisesRegex(ValueError, "partition does not match"):
            build_candidates(self.inventory, annotations)

    def test_rejects_singleton_that_reuses_a_group_member(self) -> None:
        annotations = copy.deepcopy(self.annotations)
        annotations["event_singletons"] = [{
            "article_id": "id-0",
            "event_id": "evento-id-0",
            "evidence": "synthetic singleton evidence",
        }]

        with self.assertRaisesRegex(ValueError, "repeated classified article"):
            build_candidates(self.inventory, annotations)

    def test_rejects_negative_inside_same_event_and_repeated_negative(self) -> None:
        annotations = copy.deepcopy(self.annotations)
        annotations["negative_pairs"][0]["article_ids"] = ["id-0", "id-1"]
        with self.assertRaisesRegex(ValueError, "same event"):
            build_candidates(self.inventory, annotations)
        annotations = copy.deepcopy(self.annotations)
        annotations["negative_pairs"].append({
            "article_ids": ["id-3", "id-2"],
            "evidence": "synthetic",
        })
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            build_candidates(self.inventory, annotations)


if __name__ == "__main__":
    unittest.main()
