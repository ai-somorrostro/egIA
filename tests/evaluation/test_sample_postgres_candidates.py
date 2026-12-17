from __future__ import annotations

import copy
import hashlib
import unittest

from evaluation.dataset.postgres_candidates import canonical_bytes, inventory_counts, verify_inventory
from evaluation.dataset.sample_postgres_candidates import build_sample


def inventory_for(articles: list[dict]) -> dict:
    return {
        "status": "unreviewed_not_authorized_for_training",
        "records_sha256": hashlib.sha256(canonical_bytes(articles)).hexdigest(),
        "counts": inventory_counts(articles),
        "articles": articles,
    }


class CandidateSampleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.articles = [
            {
                "article_id": f"id-{i:03}",
                "media": "small" if i == 0 else ("first" if i < 80 else "second"),
                "language": "es",
                "body_sha256": f"{i:064x}",
                "quality_flags": ["missing_modified"] if i == 0 else [],
            }
            for i in range(110)
        ]

    def test_exact_reproducible_sample_preserves_minor_media(self) -> None:
        inventory = inventory_for(self.articles)
        sample = build_sample(inventory)
        self.assertEqual(len(sample["articles"]), 100)
        self.assertEqual(sample, build_sample(inventory))
        self.assertEqual(sample["counts"]["media"]["small"], 1)
        self.assertIn("id-000", [row["article_id"] for row in sample["articles"]])
        self.assertEqual(sample["selection"]["parent_records_sha256"], inventory["records_sha256"])
        verify_inventory(sample)

    def test_blocks_date_anomalies_and_both_exact_duplicates(self) -> None:
        articles = copy.deepcopy(self.articles)
        articles[1]["quality_flags"] = ["published_after_scraped"]
        articles[2]["body_sha256"] = articles[3]["body_sha256"]
        sample = build_sample(inventory_for(articles))
        ids = {row["article_id"] for row in sample["articles"]}
        self.assertTrue({"id-001", "id-002", "id-003"}.isdisjoint(ids))
        self.assertEqual(sample["selection"]["eligible_count"], 107)

    def test_rejects_insufficient_candidates(self) -> None:
        with self.assertRaisesRegex(ValueError, "100 required"):
            build_sample(inventory_for(self.articles[:99]))


if __name__ == "__main__":
    unittest.main()
