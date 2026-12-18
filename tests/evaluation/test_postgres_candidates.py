from __future__ import annotations

import copy
import unittest
from datetime import datetime, timedelta, timezone

from evaluation.dataset.postgres_candidates import build_inventory, verify_inventory


class Cursor:
    def __init__(self, rows: list[tuple]) -> None:
        self.rows = rows
        self.commands: list[str] = []
        self.observed = datetime(2026, 12, 17, tzinfo=timezone.utc)

    def execute(self, query: str) -> None:
        self.commands.append(query)

    def fetchone(self) -> tuple:
        return (self.observed,)

    def __iter__(self):
        return iter(self.rows)


class PostgresCandidateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 17, tzinfo=timezone.utc)
        self.row = (
            "id-1", "media", "topic", "es", "scraped",
            self.now + timedelta(days=1), self.now + timedelta(hours=1),
            self.now, self.now, self.now, 123, "a" * 64, "b" * 64,
        )

    def test_inventory_flags_dates_and_contains_no_article_text(self) -> None:
        cursor = Cursor([self.row])
        inventory = build_inventory(cursor)
        verify_inventory(inventory)
        article = inventory["articles"][0]
        self.assertEqual(
            article["quality_flags"],
            ["published_after_observation", "published_after_scraped", "modified_after_scraped"],
        )
        self.assertEqual(article["published_at_utc"], "2026-12-18T00:00:00+00:00")
        self.assertNotIn("body", article)
        self.assertNotIn("title", article)
        self.assertEqual(inventory["status"], "unreviewed_not_authorized_for_training")

    def test_mutated_records_duplicate_or_empty_are_rejected(self) -> None:
        inventory = build_inventory(Cursor([self.row]))
        modified = copy.deepcopy(inventory)
        modified["articles"][0]["word_count"] = 0
        with self.assertRaisesRegex(ValueError, "checksum"):
            verify_inventory(modified)
        modified = copy.deepcopy(inventory)
        modified["counts"]["media"]["media"] = 0
        with self.assertRaisesRegex(ValueError, "counts do not match"):
            verify_inventory(modified)
        with self.assertRaisesRegex(ValueError, "duplicate article ID"):
            build_inventory(Cursor([self.row, self.row]))
        with self.assertRaisesRegex(ValueError, "no records"):
            build_inventory(Cursor([]))

    def test_missing_dates_are_explicit(self) -> None:
        row = list(self.row)
        row[5:8] = [None, None, None]
        inventory = build_inventory(Cursor([tuple(row)]))
        self.assertEqual(
            inventory["articles"][0]["quality_flags"],
            ["missing_published", "missing_scraped", "missing_modified"],
        )


if __name__ == "__main__":
    unittest.main()
