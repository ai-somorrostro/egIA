from __future__ import annotations

import json
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from evaluation.synthesis.contracts import text_hash
from evaluation.synthesis.judging import anonymous_payload, judge_response
import test_synthesis_rubric


def completion(content: str) -> dict[str, object]:
    return {"choices": [{"finish_reason": "stop", "message": {"content": content}}]}


class SynthesisJudgingTests(unittest.TestCase):
    def setUp(self) -> None:
        fixture = test_synthesis_rubric.SynthesisRubricTests()
        fixture.setUp()
        self.fixture = fixture
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)

    def judge(self, transport, **overrides):
        fixture = self.fixture
        arguments = {
            "case": fixture.case, "passages": fixture.dataset.passages,
            "reference": fixture.reference, "answer": fixture.answer,
            "judge_identity": {"name": "gemma", "artifact": "sha256:fixture"},
            "calibration_sha256": text_hash("calibration"),
            "audit_dir": self.directory, "transport": transport,
        }
        return judge_response(**(arguments | overrides))

    def test_retry_preserves_both_attempts_and_reuses_cache(self) -> None:
        calls = []

        def transport(request):
            calls.append(deepcopy(request))
            if len(calls) == 1:
                return completion("{invalid json")
            return completion(json.dumps(self.fixture.judgment))

        result = self.judge(transport)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(len(result["attempts"]), 2)
        self.assertIn("validación", calls[1]["messages"][-1]["content"])
        self.assertEqual(self.judge(lambda _: self.fail("cache was not reused")), result)

    def test_invalid_after_retry_and_cache_identity(self) -> None:
        calls = []

        def invalid(request):
            calls.append(request)
            return completion("{}")

        first = self.judge(invalid)
        self.assertEqual(first["status"], "failed")
        self.assertEqual(len(first["attempts"]), 2)
        self.assertEqual(self.judge(lambda _: self.fail("invalid result was retried")), first)
        changed = replace(self.fixture.reference, expected_behavior="Otra referencia")
        self.judge(invalid, reference=changed)
        self.judge(invalid, calibration_sha256=text_hash("other"))
        self.judge(invalid, judge_identity={"name": "qwen3", "artifact": "sha256:fixture"})
        with patch("evaluation.synthesis.judging.RUBRIC", "Rúbrica modificada"):
            self.judge(invalid)
        self.assertEqual(len(calls), 10)

    def test_transport_failure_is_recorded_and_not_silently_retried(self) -> None:
        def disconnected(_):
            raise OSError("connection closed")

        with self.assertRaisesRegex(OSError, "connection closed"):
            self.judge(disconnected)
        result = self.judge(lambda _: self.fail("transport failure was retried"))
        self.assertEqual(result["status"], "failed")
        self.assertIn("connection closed", result["error"])

    def test_tampered_cached_judgment_is_rejected(self) -> None:
        result = self.judge(lambda _: completion(json.dumps(self.fixture.judgment)))
        path = self.directory / f"{result['cache_key']}.json"
        result["judgment"]["clarity"]["score"] = 1
        path.write_text(json.dumps(result), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "differs from its completion"):
            self.judge(lambda _: self.fail("cache was not validated"))

    def test_resume_after_first_invalid_attempt(self) -> None:
        calls = 0

        def interrupted(request):
            nonlocal calls
            calls += 1
            if calls == 1:
                return completion("{}")
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.judge(interrupted)
        result = self.judge(lambda _: completion(json.dumps(self.fixture.judgment)))
        self.assertEqual(result["status"], "complete")
        self.assertEqual(len(result["attempts"]), 2)

    def test_changed_candidate_answer_does_not_reuse_judgment(self) -> None:
        calls = []

        def transport(request):
            calls.append(request)
            return completion(json.dumps(self.fixture.judgment))

        first = self.judge(transport)
        self.assertEqual(self.judge(transport), first)
        changed = self.judge(transport, answer=self.fixture.answer + " Gracias.")
        self.assertNotEqual(first["cache_key"], changed["cache_key"])
        self.assertEqual(len(calls), 2)

    def test_anonymous_payload_omits_model_and_reference_provenance(self) -> None:
        fixture = self.fixture
        payload = anonymous_payload(
            fixture.case, fixture.dataset.passages, fixture.reference, fixture.answer,
        )
        self.assertEqual(set(payload), {"question", "passages", "reference", "answer"})
        self.assertNotIn("case_id", json.dumps(payload))
        self.assertNotIn("review", json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
