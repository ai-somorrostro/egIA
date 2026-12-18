from __future__ import annotations

import copy
import hashlib
import unittest

from evaluation.dataset.phase1_review import new_review
from evaluation.dataset.postgres_candidates import canonical_bytes, inventory_counts
from evaluation.dataset.validate_training_pairs import validate_pairs, validate_passage_references


class TrainingPairValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        rows = [
            {
                "article_id": f"id-{i}",
                "media": "synthetic",
                "language": "es",
                "body_sha256": str(i) * 64,
                "content_sha256": str(i + 3) * 64,
                "quality_flags": [],
            }
            for i in range(5)
        ]
        self.inventory = {
            "status": "unreviewed_not_authorized_for_training",
            "records_sha256": hashlib.sha256(canonical_bytes(rows)).hexdigest(),
            "counts": inventory_counts(rows),
            "articles": rows,
        }
        self.review = new_review(self.inventory)
        for i, row in enumerate(self.review["articles"]):
            row.update(
                partition="train" if i < 2 else "validation",
                event_id=f"event-{i}",
                event_evidence="synthetic evidence",
                event_reviewer="synthetic reviewer",
                rights_status="approved",
                rights_scope=["training", "evaluation"],
                rights_reference="synthetic permission",
            )
        self.data = {
            "schema_version": 1,
            "inventory_records_sha256": self.inventory["records_sha256"],
            "pairs": [{
                "query_id": "q",
                "query_text": "Pregunta sintética",
                "event_id": "event-0",
                "positive_article_id": "id-0",
                "negative_article_id": "id-1",
                "positive_evidence": "synthetic positive",
                "negative_evidence": "synthetic negative",
                "reviewer": "synthetic reviewer",
            }],
        }

    def test_accepts_reviewed_synthetic_triplet(self) -> None:
        self.assertEqual(validate_pairs(self.inventory, self.review, self.data), {"triplets": 1, "queries": 1})

    def test_rejects_pending_rights(self) -> None:
        self.review["articles"][0]["rights_status"] = "pending"
        with self.assertRaisesRegex(ValueError, "metadata review"):
            validate_pairs(self.inventory, self.review, self.data)

    def test_rejects_cross_partition_and_same_event_negative(self) -> None:
        self.data["pairs"][0]["negative_article_id"] = "id-2"
        with self.assertRaisesRegex(ValueError, "another partition"):
            validate_pairs(self.inventory, self.review, self.data)
        self.data["pairs"][0]["negative_article_id"] = "id-0"
        with self.assertRaisesRegex(ValueError, "identical events"):
            validate_pairs(self.inventory, self.review, self.data)

    def test_rejects_inconsistent_query_id_and_duplicate_triplet(self) -> None:
        duplicate = copy.deepcopy(self.data["pairs"][0])
        self.data["pairs"].append(duplicate)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            validate_pairs(self.inventory, self.review, self.data)
        duplicate["positive_article_id"] = "id-1"
        duplicate["negative_article_id"] = "id-0"
        duplicate["event_id"] = "event-1"
        with self.assertRaisesRegex(ValueError, "inconsistent text or event"):
            validate_pairs(self.inventory, self.review, self.data)

    def test_accepts_validation_triplet_and_checks_passage_references(self) -> None:
        validation_review = copy.deepcopy(self.review)
        validation_review["articles"][2].update(event_id="validation-event")
        validation_review["articles"][3].update(event_id="validation-event")
        validation_review["articles"][4].update(event_id="other-event")
        validation_data = {
            "schema_version": 1,
            "inventory_records_sha256": self.inventory["records_sha256"],
            "pairs": [{
                "query_id": "validation-query",
                "query_article_id": "id-2",
                "query_text": "Consulta de validación",
                "event_id": "validation-event",
                "positive_article_id": "id-3",
                "positive_passage_chunk_id": "id-3:0",
                "negative_article_id": "id-4",
                "negative_passage_chunk_id": "id-4:0",
                "partition": "validation",
                "positive_evidence": "positive evidence",
                "negative_evidence": "negative evidence",
                "reviewer": "synthetic reviewer",
            }],
        }
        passages = {
            "schema_version": 1,
            "inventory_records_sha256": self.inventory["records_sha256"],
            "passages": [
                {
                    "chunk_id": chunk_id,
                    "article_id": article_id,
                    "partition": "validation",
                    "event_id": event_id,
                    "text": text,
                    "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                }
                for chunk_id, article_id, event_id, text in (
                    ("id-3:0", "id-3", "validation-event", "Positive passage."),
                    ("id-4:0", "id-4", "other-event", "Negative passage."),
                )
            ],
        }

        self.assertEqual(
            validate_pairs(self.inventory, validation_review, validation_data),
            {"triplets": 1, "queries": 1},
        )
        self.assertEqual(
            validate_passage_references(validation_data, passages),
            {"passage_references": 2},
        )

        passages["passages"][1]["text"] = "Changed negative passage."
        with self.assertRaisesRegex(ValueError, "Corrupt negative passage"):
            validate_passage_references(validation_data, passages)


if __name__ == "__main__":
    unittest.main()
