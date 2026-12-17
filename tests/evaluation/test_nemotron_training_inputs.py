from __future__ import annotations

import unittest

from evaluation.models.train_nemotron_synthetic import tokenize_embedding_input


class NemotronTrainingInputTests(unittest.TestCase):
    def test_uses_production_query_and_passage_formatting(self) -> None:
        class Tokenizer:
            def __init__(self) -> None:
                self.prompts: list[str] = []

            def __call__(self, prompt: str, *, return_tensors: str) -> dict[str, str]:
                self.prompts.append(prompt)
                return {"return_tensors": return_tensors}

        tokenizer = Tokenizer()

        tokenize_embedding_input(tokenizer, "query", "  consulta sintética  ", "prefix")
        tokenize_embedding_input(tokenizer, "passage", "texto sintético", "prefix")

        self.assertEqual(tokenizer.prompts, ["query: consulta sintética", "passage: texto sintético"])


if __name__ == "__main__":
    unittest.main()
