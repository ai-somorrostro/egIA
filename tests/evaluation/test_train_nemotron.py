from __future__ import annotations

import unittest

from evaluation.models.train_nemotron import _prepare_examples, training_gate


class NemotronTrainerGateTests(unittest.TestCase):
    def test_rejects_test_examples_in_training_input(self) -> None:
        with self.assertRaisesRegex(ValueError, "must not contain 'test'"):
            _prepare_examples({"pairs": [{"partition": "test"}]}, {"passages": []})

    def test_candidate_dataset_cannot_start_training(self) -> None:
        with self.assertRaisesRegex(ValueError, "not marked human_approved"):
            training_gate(
                {
                    "status": "candidate_only_not_training_ready",
                    "training_ready": False,
                    "pairs": [{"label_status": "assistant_candidate_not_human_confirmed"}],
                },
                authorize_gpu_training=True,
                confirm_human_labels=True,
                confirm_model_parity=True,
                pooling_activation="tanh",
            )

    def test_training_requires_explicit_gpu_label_and_parity_gates(self) -> None:
        approved = {
            "status": "human_approved",
            "training_ready": True,
            "human_approval_reference": "review-record",
            "pairs": [{"label_status": "human_approved"}],
        }
        with self.assertRaisesRegex(ValueError, "authorize-gpu-training"):
            training_gate(
                approved,
                authorize_gpu_training=False,
                confirm_human_labels=True,
                confirm_model_parity=True,
                pooling_activation="tanh",
            )
        training_gate(
            approved,
            authorize_gpu_training=True,
            confirm_human_labels=True,
            confirm_model_parity=True,
            pooling_activation="tanh",
        )

    def test_experimental_ai_data_requires_local_parity_and_keeps_provenance(self) -> None:
        candidate = {
            "status": "candidate_only_not_training_ready",
            "training_ready": False,
            "pairs": [{"label_status": "assistant_candidate_not_human_confirmed"}],
        }
        kwargs = dict(
            authorize_gpu_training=True,
            confirm_human_labels=False,
            confirm_model_parity=False,
            pooling_activation="identity",
            experimental_ai_labels=True,
        )
        with self.assertRaisesRegex(ValueError, "local runtime parity"):
            training_gate(candidate, **kwargs)
        training_gate(candidate, **kwargs, confirm_local_runtime_parity=True)
        candidate["pairs"][0]["label_status"] = "human_approved"
        with self.assertRaisesRegex(ValueError, "AI-label provenance"):
            training_gate(candidate, **kwargs, confirm_local_runtime_parity=True)


if __name__ == "__main__":
    unittest.main()
