from __future__ import annotations

import unittest
from datetime import date, datetime, timezone

from evaluation.dataset.postgres_profile import collect_profile


class Cursor:
    def __init__(self) -> None:
        self.commands: list[str] = []
        self.results = iter(
            [
                (datetime(2026, 12, 17, tzinfo=timezone.utc), 2, None, None, None, None, 2, 0, 2, 0, 0, 0, 0),
                [("example", 2)],
                [("es", 2)],
                [(date(2026, 12, 17), 2)],
            ]
        )

    def execute(self, query: str) -> None:
        self.commands.append(query)

    def fetchone(self) -> tuple:
        return next(self.results)

    def fetchall(self) -> list:
        return next(self.results)


class PostgresProfileTests(unittest.TestCase):
    def test_profile_contains_aggregates_without_article_text(self) -> None:
        cursor = Cursor()
        profile = collect_profile(cursor)
        self.assertEqual(profile["summary"]["articles"], 2)
        self.assertEqual(profile["summary"]["observed_at"], "2026-12-17T00:00:00+00:00")
        self.assertEqual(profile["capture_days_utc_latest_45"][0]["utc_day"], "2026-12-17")
        self.assertTrue(all(command.strip().upper().startswith("SELECT ") for command in cursor.commands))
        self.assertNotIn("body", " ".join(cursor.commands).lower())
        self.assertNotIn("title", " ".join(cursor.commands).lower())


if __name__ == "__main__":
    unittest.main()
