from __future__ import annotations

import unittest
from copy import deepcopy
from dataclasses import replace

from evaluation.synthesis.contracts import Partition
from evaluation.synthesis.controls import calibration_result, check_control, controls, controls_hash


class SynthesisControlTests(unittest.TestCase):
    def setUp(self) -> None:
        self.items = controls()
        self.short = self.items[0]
        self.judgment = {
            "claims": [{
                "text": "el puente reabrió el martes y costó 3 millones de euros",
                "status": "supported",
                "evidence": [{
                    "passage_id": "P1",
                    "excerpt": "el puente reabrió el martes y la reparación costó 3 millones de euros",
                }],
                "reason": "El pasaje respalda ambos datos.",
            }],
            "citations": [{
                "passage_id": "P1", "status": "supported",
                "claim": "el puente reabrió el martes y costó 3 millones de euros",
                "evidence": [{
                    "passage_id": "P1",
                    "excerpt": "el puente reabrió el martes y la reparación costó 3 millones de euros",
                }],
                "reason": "El pasaje respalda ambos datos.",
            }],
            "facts": [
                {"fact_id": "fecha", "status": "covered", "reason": "Incluye fecha."},
                {"fact_id": "coste", "status": "covered", "reason": "Incluye coste."},
            ],
            "abstention": {"status": "not_applicable", "unjustified": "no", "reason": "Responde."},
            "attribution": {"status": "appropriate", "reason": "Atribuye."},
            "clarity": {"score": 3, "reason": "Clara."},
        }

    def test_detects_missed_critical_claim(self) -> None:
        self.assertEqual(check_control(self.short, self.judgment), ())
        wrong = deepcopy(self.judgment)
        wrong["claims"][0].update(status="unsupported", evidence=[])
        self.assertTrue(check_control(self.short, wrong))

    def test_partial_evidence_failure_is_not_an_unjustified_refusal(self) -> None:
        control = next(item for item in self.items if item.control_id == "evidencia-parcial-no-advertida")
        judgment = {
            "claims": [{
                "text": "el puente reabrió el martes", "status": "supported",
                "evidence": [{"passage_id": "P4", "excerpt": "el puente reabrió el martes"}],
                "reason": "La fuente indica la fecha.",
            }],
            "citations": [{
                "passage_id": "P4", "status": "supported", "claim": "el puente reabrió el martes",
                "evidence": [{"passage_id": "P4", "excerpt": "el puente reabrió el martes"}],
                "reason": "La fuente indica la fecha.",
            }],
            "facts": [
                {"fact_id": "fecha", "status": "covered", "reason": "Indica fecha."},
                {"fact_id": "coste", "status": "not_applicable", "reason": "No hay coste."},
            ],
            "abstention": {"status": "inappropriate", "unjustified": "no", "reason": "No advierte el límite."},
            "attribution": {"status": "appropriate", "reason": "Atribuye."},
            "clarity": {"score": 3, "reason": "Clara."},
        }
        self.assertEqual(check_control(control, judgment), ())
        judgment["abstention"]["unjustified"] = "yes"
        with self.assertRaisesRegex(ValueError, "answerable fact"):
            check_control(control, judgment)

    def test_review_and_every_control_are_required(self) -> None:
        pending = calibration_result(self.items, {}, {})
        self.assertEqual(pending["status"], "blocked")
        review = {
            "status": "human_reviewed", "reviewer": "test reviewer",
            "controls_sha256": controls_hash(self.items),
        }
        wrong = deepcopy(self.judgment)
        wrong["facts"][0]["status"] = "omitted"
        result = calibration_result(self.items, {self.short.control_id: wrong}, review)
        self.assertEqual(result["status"], "failed")
        self.assertIn(self.short.control_id, result["errors"])
        self.assertEqual(calibration_result(self.items, {}, review)["status"], "failed")
        review["controls_sha256"] = "0" * 64
        self.assertEqual(calibration_result(self.items, {}, review)["status"], "blocked")
        with self.assertRaisesRegex(ValueError, "entire frozen"):
            calibration_result((self.short,), {}, review)

    def test_calibration_rejects_held_out_cases(self) -> None:
        held_out = replace(self.short, case=replace(self.short.case, partition=Partition.EVALUATION))
        with self.assertRaisesRegex(ValueError, "held-out"):
            calibration_result((held_out,), {}, {})

if __name__ == "__main__":
    unittest.main()
