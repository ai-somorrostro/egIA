from __future__ import annotations

import unittest

from evaluation.dataset.temporal_split import TEST_QUERIES, build_split


def article(article_id: str, editorial: str | None) -> dict:
    return {
        "id": article_id,
        "source_paths": [f"data/{article_id}.md"],
        "dates": {
            "editorial": (
                {"normalized": editorial, "precision": "day"}
                if editorial is not None
                else None
            )
        },
    }


class TemporalSplitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.snapshot = {
            "snapshot_id": "example",
            "articles": [
                article("train", "2026-10-31"),
                article("val", "2026-11-19"),
                article("test", "2026-11-20"),
                article("quarantine", "2026-10-01"),
                article("unknown", None),
            ],
        }
        self.events = [{"event_id": "event", "partition": "evaluation"}]
        self.queries = [
            {"query_id": query_id, "event_id": "event"} for query_id in TEST_QUERIES
        ]
        self.judgments = [
            {
                "query_id": TEST_QUERIES[0],
                "article_id": "quarantine",
                "review_status": "ai_reviewed",
                "relevance": 1,
            },
            {
                "query_id": TEST_QUERIES[0],
                "article_id": "val",
                "review_status": "unreviewed",
                "relevance": None,
            },
        ]

    def test_boundaries_and_conservative_quarantine(self) -> None:
        result = build_split(self.snapshot, self.queries, self.events, self.judgments)
        groups = result["groups"]
        self.assertEqual([x["article_id"] for x in groups["train_candidates"]], ["train"])
        self.assertEqual([x["article_id"] for x in groups["validation_candidates"]], ["val"])
        self.assertEqual([x["article_id"] for x in groups["test_candidates"]], ["test"])
        quarantined = {x["article_id"]: x for x in groups["quarantine"]}
        self.assertEqual(quarantined["unknown"]["reason"], "unknown_editorial_date")
        self.assertEqual(
            quarantined["quarantine"]["linked_evaluation_queries"], [TEST_QUERIES[0]]
        )
        self.assertEqual(result["status"], "blocked_provisional_not_training_ready")

    def test_invalid_references_and_duplicate_articles_fail(self) -> None:
        self.judgments[0]["article_id"] = "missing"
        with self.assertRaisesRegex(ValueError, "unknown query or article"):
            build_split(self.snapshot, self.queries, self.events, self.judgments)
        self.snapshot["articles"].append(self.snapshot["articles"][0])
        with self.assertRaisesRegex(ValueError, "Duplicate article"):
            build_split(self.snapshot, self.queries, self.events, [])

    def test_missing_candidate_test_query_fails(self) -> None:
        with self.assertRaisesRegex(ValueError, "Candidate test queries"):
            build_split(self.snapshot, self.queries[:-1], self.events, [])

    def test_invalid_editorial_date_fails(self) -> None:
        self.snapshot["articles"][0]["dates"]["editorial"]["normalized"] = "2026-10-31x"
        with self.assertRaisesRegex(ValueError, "Invalid editorial date"):
            build_split(self.snapshot, self.queries, self.events, self.judgments)

    def test_known_event_propagates_quarantine_to_earlier_candidates(self) -> None:
        event_groups = {
            "snapshot_id": "example",
            "groups": [{"event_id": "shared", "article_ids": ["val", "quarantine"]}],
        }
        result = build_split(
            self.snapshot, self.queries, self.events, self.judgments, event_groups
        )
        quarantined = {row["article_id"]: row for row in result["groups"]["quarantine"]}
        self.assertEqual(quarantined["val"]["reason"], "known_related_event")
        self.assertEqual(quarantined["val"]["related_article_ids"], ["quarantine"])
        self.assertEqual(result["groups"]["validation_candidates"], [])

    def test_known_event_from_later_partition_and_invalid_group(self) -> None:
        groups = {
            "snapshot_id": "example",
            "groups": [{"event_id": "shared", "article_ids": ["train", "test"]}],
        }
        result = build_split(self.snapshot, self.queries, self.events, [], groups)
        self.assertNotIn(
            "train", [row["article_id"] for row in result["groups"]["train_candidates"]]
        )
        self.assertEqual(result["groups"]["test_candidates"][0]["article_id"], "test")
        groups["groups"][0]["article_ids"] = ["train", "missing"]
        with self.assertRaisesRegex(ValueError, "Invalid event group"):
            build_split(self.snapshot, self.queries, self.events, [], groups)

    def test_overlapping_event_groups_fail_instead_of_silently_leaking(self) -> None:
        groups = {
            "snapshot_id": "example",
            "groups": [
                {"event_id": "first", "article_ids": ["train", "val"]},
                {"event_id": "second", "article_ids": ["val", "test"]},
            ],
        }
        with self.assertRaisesRegex(ValueError, "overlapping event groups"):
            build_split(self.snapshot, self.queries, self.events, [], groups)


if __name__ == "__main__":
    unittest.main()
