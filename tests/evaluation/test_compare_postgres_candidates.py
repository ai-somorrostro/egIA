from __future__ import annotations

import copy
import hashlib
import unittest

from evaluation.dataset.compare_postgres_candidates import compare
from evaluation.dataset.postgres_candidates import canonical_bytes, inventory_counts


def inventory(rows: list[dict]) -> dict:
    return {
        "status": "unreviewed_not_authorized_for_training",
        "records_sha256": hashlib.sha256(canonical_bytes(rows)).hexdigest(),
        "counts": inventory_counts(rows),
        "observed_at_utc": "2026-12-17T00:00:00+00:00",
        "articles": rows,
    }


class CompareCandidatesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.row = {
            "article_id": "id",
            "media": "media",
            "topic": "topic",
            "language": "es",
            "source_origin": "scraped",
            "published_at_utc": "2026-12-16T00:00:00+00:00",
            "modified_at_utc": None,
            "scraped_at_utc": "2026-12-16T01:00:00+00:00",
            "ingested_at_utc": "2026-12-16T02:00:00+00:00",
            "updated_at_utc": "2026-12-16T02:00:00+00:00",
            "word_count": 100,
            "body_sha256": "a" * 64,
            "content_sha256": "b" * 64,
            "quality_flags": ["missing_modified"],
        }

    def test_detects_content_and_metadata_changes(self) -> None:
        changed = copy.deepcopy(self.row)
        changed["content_sha256"] = "c" * 64
        changed["topic"] = "other"
        result = compare(inventory([self.row]), inventory([changed]))
        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["changed"][0]["fields"], ["topic", "content_sha256"])
        self.assertEqual(result["missing"], [])

    def test_detects_missing_record_without_treating_extra_as_change(self) -> None:
        another = copy.deepcopy(self.row)
        another["article_id"] = "other"
        result = compare(inventory([self.row]), inventory([another]))
        self.assertEqual(result["missing"], ["id"])
        self.assertEqual(result["changed"], [])

    def test_identical_references_are_valid(self) -> None:
        result = compare(inventory([self.row]), inventory([self.row]))
        self.assertEqual(result["changed"], [])
        self.assertEqual(result["missing"], [])


if __name__ == "__main__":
    unittest.main()
