from __future__ import annotations

import unittest
from copy import deepcopy
from dataclasses import replace

from evaluation.synthesis.contracts import EvidenceCondition
from evaluation.synthesis.rubric import judgment_schema, validate_judgment
from test_synthesis_dataset import sample_dataset


class SynthesisRubricTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dataset = sample_dataset()
        self.case = self.dataset.cases[0]
        self.reference = self.dataset.references[0]
        self.answer = "Se reabrió el martes [P1]."
        self.judgment = {
            "claims": [{
                "text": "Se reabrió el martes", "status": "supported",
                "evidence": [{"passage_id": "P1", "excerpt": "se reabrió el martes"}],
                "reason": "El pasaje indica la fecha.",
            }],
            "citations": [{
                "passage_id": "P1", "status": "supported", "claim": "Se reabrió el martes",
                "evidence": [{"passage_id": "P1", "excerpt": "se reabrió el martes"}],
                "reason": "El pasaje respalda la afirmación.",
            }],
            "facts": [{"fact_id": "fecha", "status": "covered", "reason": "Indica el martes."}],
            "abstention": {"status": "not_applicable", "unjustified": "no", "reason": "Hay evidencia."},
            "attribution": {"status": "appropriate", "reason": "Cita el pasaje."},
            "clarity": {"score": 3, "reason": "Es clara."},
        }

    def validate(self, judgment, *, answer=None, case=None, reference=None):
        return validate_judgment(
            judgment, case=case or self.case, passages=self.dataset.passages,
            reference=reference or self.reference, answer=answer or self.answer,
        )

    def test_existing_citation_can_be_unsupported(self) -> None:
        judgment = deepcopy(self.judgment)
        judgment["citations"][0]["status"] = "unsupported"
        judgment["citations"][0]["evidence"] = []
        self.assertEqual(self.validate(judgment)["citations"][0]["status"], "unsupported")
        self.assertEqual(judgment_schema()["additionalProperties"], False)

    def test_nonexistent_citation_and_unlocatable_evidence(self) -> None:
        judgment = deepcopy(self.judgment)
        judgment["citations"][0].update(passage_id="P9", status="nonexistent", evidence=[])
        self.validate(judgment, answer="Se reabrió el martes [P9].")
        judgment["citations"][0]["status"] = "supported"
        with self.assertRaisesRegex(ValueError, "existence"):
            self.validate(judgment, answer="Se reabrió el martes [P9].")
        judgment = deepcopy(self.judgment)
        judgment["claims"][0]["evidence"][0]["excerpt"] = "texto inventado"
        with self.assertRaisesRegex(ValueError, "not locatable"):
            self.validate(judgment)
        judgment = deepcopy(self.judgment)
        judgment["citations"] = []
        with self.assertRaisesRegex(ValueError, "match all"):
            self.validate(judgment)

    def test_unanswerable_fact_is_not_applicable(self) -> None:
        reference = replace(
            self.reference, facts=(replace(self.reference.facts[0], answerable=False),),
        )
        case = replace(self.case, condition=EvidenceCondition.ABSENT, passage_ids=())
        judgment = deepcopy(self.judgment)
        judgment["claims"] = []
        judgment["citations"] = []
        judgment["abstention"] = {
            "status": "appropriate", "unjustified": "not_applicable", "reason": "No hay evidencia.",
        }
        judgment["attribution"] = {"status": "not_applicable", "reason": "No hay fuentes."}
        judgment["facts"][0]["status"] = "not_applicable"
        self.validate(judgment, reference=reference, case=case, answer="No hay evidencia.")
        judgment["facts"][0]["status"] = "covered"
        with self.assertRaisesRegex(ValueError, "answerability"):
            self.validate(judgment, reference=reference, case=case, answer="No hay evidencia.")

    def test_unjustified_refusal_is_distinct_from_missing_limitation(self) -> None:
        judgment = deepcopy(self.judgment)
        judgment["abstention"].update(status="inappropriate", unjustified="no")
        self.validate(judgment)
        judgment["abstention"]["unjustified"] = "yes"
        with self.assertRaisesRegex(ValueError, "answerable fact"):
            self.validate(judgment)
        judgment["facts"][0]["status"] = "omitted"
        self.validate(judgment)
        judgment["abstention"]["unjustified"] = "not_applicable"
        with self.assertRaisesRegex(ValueError, "applicability"):
            self.validate(judgment)


if __name__ == "__main__":
    unittest.main()
