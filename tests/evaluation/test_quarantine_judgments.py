from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluation.dataset.quarantine_judgments import quarantine


class JudgmentQuarantineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.data = Path(self.temporary.name)
        content = b"article"
        (self.data / "article.md").write_bytes(content)
        self.article_id = "sha256:" + hashlib.sha256(content).hexdigest()
        self.matrix = {
            "snapshot_id": "snapshot",
            "judgments": [
                {
                    "query_id": "q",
                    "article_id": self.article_id,
                    "review_status": "ai_reviewed",
                    "relevance": 1,
                    "approaches": ["a"],
                }
            ],
        }
        self.matrix_bytes = json.dumps(self.matrix).encode()
        self.audit = {
            "snapshot_id": "snapshot",
            "judgments_sha256": hashlib.sha256(self.matrix_bytes).hexdigest(),
            "action": "withdraw_positive_pending_independent_review",
            "reviewer": "assistant",
            "limitations": "not gold",
            "articles": [
                {
                    "article_id": self.article_id,
                    "source_path": "article.md",
                    "reason": "Different event",
                    "query_ids": ["q"],
                }
            ],
        }

    def test_withdrawal_preserves_original_and_does_not_make_human_label(self) -> None:
        result = quarantine(self.matrix_bytes, self.audit, self.data)
        row = result["judgments"][0]
        self.assertEqual(result["dataset"], "AI-only-partial-with-quarantined-judgments")
        self.assertEqual(row["review_status"], "unreviewed")
        self.assertIsNone(row["relevance"])
        self.assertEqual(row["approaches"], [])
        self.assertEqual(row["quarantine_provenance"]["original_judgment"], self.matrix["judgments"][0])

    def test_rejects_stale_matrix_and_article(self) -> None:
        with self.assertRaisesRegex(ValueError, "matrix hash"):
            quarantine(self.matrix_bytes + b" ", self.audit, self.data)
        (self.data / "article.md").write_text("changed")
        with self.assertRaisesRegex(ValueError, "differs from audited content"):
            quarantine(self.matrix_bytes, self.audit, self.data)

    def test_rejects_unknown_pair_and_duplicate_audit(self) -> None:
        self.audit["articles"][0]["query_ids"] = ["missing"]
        with self.assertRaisesRegex(ValueError, "absent from AI matrix"):
            quarantine(self.matrix_bytes, self.audit, self.data)
        self.audit["articles"][0]["query_ids"] = ["q", "q"]
        with self.assertRaisesRegex(ValueError, "Duplicate audited pair"):
            quarantine(self.matrix_bytes, self.audit, self.data)


if __name__ == "__main__":
    unittest.main()
