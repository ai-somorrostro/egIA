from __future__ import annotations

import json
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

from evaluation.synthesis.context import (
    TokenBudget,
    pack_candidate_context,
    pack_context,
    task_messages,
    transformers_counter,
)
from evaluation.synthesis.contracts import EvidenceCondition, ReviewStatus
from evaluation.synthesis.review_references import review_reduced_context
from test_synthesis_dataset import sample_dataset


class ContextPackingTests(unittest.TestCase):
    def setUp(self) -> None:
        dataset = sample_dataset()
        self.first = dataset.passages[0]
        self.second = replace(self.first, passage_id="P2")
        self.third = replace(self.first, passage_id="P3")
        self.passages = (self.first, self.second, self.third)
        self.case = replace(dataset.cases[0], passage_ids=("P1", "P2", "P3"))
        self.reference = replace(
            dataset.references[0],
            facts=(replace(dataset.references[0].facts[0], supporting_passage_ids=("P2",)),),
        )

    @staticmethod
    def count(messages):
        return 10 + 5 * len(json.loads(messages[1]["content"])["passages"])

    def test_strictest_budget_keeps_prefix_and_invalidates_review(self) -> None:
        budgets = {
            "a": TokenBudget(30, 10, self.count),
            "b": TokenBudget(40, 10, self.count),
        }
        result = pack_context(self.case, self.passages, self.reference, budgets, {"a", "b"})
        self.assertEqual(result.included, ("P1", "P2"))
        self.assertEqual(result.omitted, ("P3",))
        self.assertEqual(result.token_counts, {"a": 20, "b": 20})
        self.assertTrue(result.requires_reference_review)
        self.assertEqual(result.potentially_unavailable_facts, ())
        payload = json.loads(result.messages[1]["content"])
        self.assertEqual([item["id"] for item in payload["passages"]], ["P1", "P2"])
        self.assertNotIn("facts", payload)
        self.assertEqual(result.messages, task_messages(self.case, self.passages, ("P1", "P2")))

    def test_removed_support_is_flagged_even_if_no_passage_fits(self) -> None:
        result = pack_context(
            self.case, self.passages, self.reference,
            {"a": TokenBudget(20, 10, self.count)}, {"a"},
        )
        self.assertEqual(result.included, ())
        self.assertEqual(result.omitted, self.case.passage_ids)
        self.assertEqual(result.potentially_unavailable_facts, ("fecha",))
        self.assertTrue(result.requires_reference_review)

    def test_no_reduction_preserves_reference_review(self) -> None:
        result = pack_context(
            self.case, self.passages, self.reference,
            {"a": TokenBudget(35, 10, self.count)}, {"a"},
        )
        self.assertEqual(result.included, self.case.passage_ids)
        self.assertFalse(result.requires_reference_review)

    def test_missing_counter_or_unfit_question_is_explicit(self) -> None:
        with self.assertRaisesRegex(ValueError, "every selected profile"):
            pack_context(
                self.case, self.passages, self.reference,
                {"a": TokenBudget(20, 10, self.count)}, {"a", "b"},
            )
        with self.assertRaisesRegex(ValueError, "reservation exceed"):
            pack_context(
                self.case, self.passages, self.reference,
                {"a": TokenBudget(19, 10, self.count)}, {"a"},
            )

    def test_huggingface_counter_includes_native_chat_template(self) -> None:
        class Tokenizer:
            def apply_chat_template(self, messages, *, tokenize, add_generation_prompt, return_dict):
                self.arguments = messages, tokenize, add_generation_prompt, return_dict
                return {"input_ids": [1, 2, 3], "attention_mask": [1, 1, 1]}

        tokenizer = Tokenizer()
        messages = task_messages(self.case, self.passages)
        self.assertEqual(transformers_counter(tokenizer)(messages), 3)
        self.assertEqual(tokenizer.arguments, (messages, True, True, True))

    def test_counter_passes_thinking_setting_to_native_template(self) -> None:
        tokenizer = MagicMock()
        tokenizer.apply_chat_template.return_value = {"input_ids": [1, 2]}
        messages = task_messages(self.case, self.passages)
        self.assertEqual(transformers_counter(tokenizer, enable_thinking=False)(messages), 2)
        self.assertIs(tokenizer.apply_chat_template.call_args.kwargs["enable_thinking"], False)

    def test_candidate_packing_requires_all_selected_tokenizers(self) -> None:
        budget = TokenBudget(35, 10, self.count)
        with self.assertRaisesRegex(ValueError, "every selected profile"):
            pack_candidate_context(
                self.case, self.passages, self.reference,
                {"smollm2": budget, "qwen25": budget, "granite": budget},
            )
        packed = pack_candidate_context(
            self.case, self.passages, self.reference,
            {"smollm2": budget, "qwen25": budget, "granite": budget, "bolt": budget},
        )
        self.assertEqual(packed.included, self.case.passage_ids)
        limited = pack_candidate_context(
            self.case, self.passages, self.reference,
            {
                "smollm2": budget, "qwen25": budget, "granite": budget,
                "bolt": TokenBudget(25, 10, self.count),
            },
        )
        self.assertEqual(limited.included, ("P1",))
        self.assertEqual(limited.omitted, ("P2", "P3"))
        self.assertEqual(limited.messages, task_messages(self.case, self.passages, ("P1",)))

    def test_reduced_reference_is_reviewed_against_only_retained_context(self) -> None:
        dataset = sample_dataset()
        case, reference = dataset.cases[0], dataset.references[0]
        budget = TokenBudget(20, 10, self.count)
        packed = pack_candidate_context(
            case, dataset.passages, reference,
            {"smollm2": budget, "qwen25": budget, "granite": budget, "bolt": budget},
        )
        reduced = replace(case, condition=EvidenceCondition.ABSENT, passage_ids=())
        proposed = replace(
            reference,
            facts=(replace(reference.facts[0], answerable=False),),
            expected_behavior="Indicar que falta evidencia.",
        )
        client = MagicMock()
        client.port = 1234
        client.process = MagicMock()
        def stages(client, audit_dir, case_id, stage, payload, schema):
            if stage == "answerability":
                self.assertEqual(payload["case_context"]["passages"], [])
                self.assertNotIn("reference_sources", str(payload))
                return {"facts": [{"fact_id": "fecha", "answerable_from_case_context": False, "reason": "Sin contexto."}]}
            if stage == "support":
                return {"facts": [{"fact_id": "fecha", "supported_by_reference_sources": True, "reason": "Respaldado."}]}
            return {"reference_covers_requested_parts": True, "expected_behavior_valid": True, "reason": "Correcta."}
        with patch("evaluation.synthesis.review_references._stage_review", side_effect=stages):
            _, reviewed = review_reduced_context(
                dataset, case, packed, reduced, proposed, Path("/unused"), client,
            )
        self.assertFalse(reviewed.facts[0].answerable)
        self.assertEqual(reviewed.review.status, ReviewStatus.AI)
        with patch("evaluation.synthesis.review_references._stage_review", side_effect=stages):
            with self.assertRaisesRegex(ValueError, "support outside context"):
                review_reduced_context(
                    dataset, case, packed, reduced,
                    replace(proposed, facts=reference.facts), Path("/unused"), client,
                )
        def disagrees(client, audit_dir, case_id, stage, payload, schema):
            result = stages(client, audit_dir, case_id, stage, payload, schema)
            if stage == "answerability":
                result["facts"][0]["answerable_from_case_context"] = True
            return result
        with patch("evaluation.synthesis.review_references._stage_review", side_effect=disagrees):
            with self.assertRaisesRegex(ValueError, "References require correction"):
                review_reduced_context(dataset, case, packed, reduced, proposed, Path("/unused"), client)


if __name__ == "__main__":
    unittest.main()
