from __future__ import annotations

import copy
import hashlib
import unittest

from evaluation.dataset.phase1_review import check_review, new_review
from evaluation.dataset.postgres_candidates import canonical_bytes, inventory_counts


def inventory() -> dict:
    rows = [
        {
            "article_id": f"id-{i}",
            "media": "example",
            "language": "es",
            "body_sha256": str(i) * 64,
            "content_sha256": str(i + 2) * 64,
            "quality_flags": [],
        }
        for i in range(2)
    ]
    return {
        "status": "unreviewed_not_authorized_for_training",
        "records_sha256": hashlib.sha256(canonical_bytes(rows)).hexdigest(),
        "counts": inventory_counts(rows),
        "articles": rows,
    }


def completed_review(data: dict) -> dict:
    review = new_review(data)
    for index, row in enumerate(review["articles"]):
        row.update(
            partition="train" if index == 0 else "validation",
            event_id=f"event-{index}",
            event_evidence="documented review",
            event_reviewer="reviewer",
            rights_status="approved",
            rights_scope=["training", "evaluation"],
            rights_reference="record",
        )
    return review


class Phase1ReviewTests(unittest.TestCase):
    def test_template_reports_pending_and_is_not_training_ready(self) -> None:
        data = inventory()
        result = check_review(data, new_review(data))
        self.assertEqual(result["metadata_blockers"]["unassigned"], 2)
        self.assertEqual(result["metadata_blockers"]["rights_unresolved"], 2)
        self.assertEqual(result["metadata_blockers"]["event_review_incomplete"], 2)
        self.assertFalse(result["metadata_checks_passed"])
        self.assertFalse(result["training_ready"])

    def test_event_leak_and_rights_scope_are_detected(self) -> None:
        data = inventory()
        review = completed_review(data)
        review["articles"][1]["event_id"] = review["articles"][0]["event_id"]
        review["articles"][1]["rights_scope"] = ["training"]
        result = check_review(data, review)
        self.assertEqual(result["metadata_blockers"]["events_crossing_partitions"], 1)
        self.assertEqual(result["metadata_blockers"]["rights_unresolved"], 1)
        self.assertFalse(result["metadata_checks_passed"])

    def test_test_partition_requires_evaluation_rights_and_detects_event_leakage(self) -> None:
        data = inventory()
        review = completed_review(data)
        review["articles"][1].update(
            partition="test", rights_scope=["training"],
            event_id=review["articles"][0]["event_id"],
        )
        result = check_review(data, review)
        self.assertEqual(result["metadata_blockers"]["rights_unresolved"], 1)
        self.assertEqual(result["metadata_blockers"]["events_crossing_partitions"], 1)

    def test_complete_metadata_does_not_claim_training_readiness(self) -> None:
        data = inventory()
        result = check_review(data, completed_review(data))
        self.assertTrue(result["metadata_checks_passed"])
        self.assertFalse(result["training_ready"])

    def test_rejects_mismatched_fingerprint_or_missing_article(self) -> None:
        data = inventory()
        review = completed_review(data)
        review["articles"][0]["content_sha256"] = "changed"
        with self.assertRaisesRegex(ValueError, "fingerprint mismatch"):
            check_review(data, review)
        review = new_review(data)
        review["articles"].pop()
        with self.assertRaisesRegex(ValueError, "exactly once"):
            check_review(data, review)

    def test_exclusion_requires_reason(self) -> None:
        data = inventory()
        review = completed_review(data)
        review["articles"][0] = {**copy.deepcopy(review["articles"][0]), "partition": "excluded"}
        result = check_review(data, review)
        self.assertEqual(result["metadata_blockers"]["exclusion_reason_missing"], 1)


if __name__ == "__main__":
    unittest.main()
