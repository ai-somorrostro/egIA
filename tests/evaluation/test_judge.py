from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from evaluation.judge.client import (
    CHAT_COMPLETION_SETTINGS,
    GENERATION_SETTINGS,
    LocalJudgeClient,
    RETRY_CHAT_COMPLETION_SETTINGS,
    validate_judgment_response,
)
from evaluation.judge.config import MAX_OUTPUT_TOKENS, RETRY_MAX_OUTPUT_TOKENS
from evaluation.judge.runner import _cache_key, run_judgment_matrix


class JudgmentValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.article_text = (
            "A noticia informa que a ponte foi reaberta.\n\n"
            "O trafego foi retomado pola mañá."
        )
        self.valid_response = {
            "relevance": 1,
            "approaches": ["context"],
            "evidence": [
                {
                    "excerpt": "A noticia informa que a ponte foi reaberta.",
                    "rationale": "Responde diretamente á consulta.",
                }
            ],
            "rationale": "O artigo confirma a reapertura.",
        }

    def validate(self, response: object) -> dict[str, object]:
        return validate_judgment_response(
            response,
            article_text=self.article_text,
            approach_ids={"context"},
        )

    def test_accepts_valid_verbatim_relevant_judgment(self) -> None:
        self.assertEqual(self.validate(self.valid_response), self.valid_response)

    def test_rejects_non_verbatim_evidence(self) -> None:
        response = {
            **self.valid_response,
            "evidence": [
                {
                    "excerpt": "La ponte foi reaberta",
                    "rationale": "Responde directamente.",
                }
            ],
        }
        with self.assertRaisesRegex(ValueError, "not verbatim"):
            self.validate(response)

    def test_rejects_unbounded_rationales_and_evidence_lists(self) -> None:
        with self.assertRaisesRegex(ValueError, "rationale must not exceed"):
            self.validate({**self.valid_response, "rationale": "x" * 241})

        response = {
            **self.valid_response,
            "evidence": [
                {
                    "excerpt": self.article_text.split("\n\n")[0],
                    "rationale": "x" * 161,
                }
            ],
        }
        with self.assertRaisesRegex(ValueError, "rationale must not exceed"):
            self.validate(response)

        paragraphs = [f"paragraph {index}" for index in range(4)]
        response = {
            **self.valid_response,
            "evidence": [
                {"excerpt": paragraph, "rationale": "supports the judgment"}
                for paragraph in paragraphs
            ],
        }
        with self.assertRaisesRegex(ValueError, "must not exceed 3 paragraphs"):
            validate_judgment_response(
                response,
                article_text="\n\n".join(paragraphs),
                approach_ids={"context"},
            )

    def test_rejects_relevance_without_evidence_and_unknown_approaches(self) -> None:
        with self.assertRaisesRegex(ValueError, "require approaches and evidence"):
            self.validate(
                {
                    "relevance": 1,
                    "approaches": [],
                    "evidence": [],
                    "rationale": "No hay pruebas.",
                }
            )
        response = {
            **self.valid_response,
            "approaches": ["unknown"],
        }
        with self.assertRaisesRegex(ValueError, "unknown approaches"):
            self.validate(response)

    def test_runtime_only_settings_are_not_sent_as_api_parameters(self) -> None:
        self.assertEqual(CHAT_COMPLETION_SETTINGS["max_tokens"], MAX_OUTPUT_TOKENS)
        self.assertEqual(
            RETRY_CHAT_COMPLETION_SETTINGS["max_tokens"],
            RETRY_MAX_OUTPUT_TOKENS,
        )
        self.assertNotIn("context_size", CHAT_COMPLETION_SETTINGS)
        self.assertNotIn("reasoning", CHAT_COMPLETION_SETTINGS)
        self.assertIn("context_size", GENERATION_SETTINGS)

    def test_invalid_evidence_gets_one_correction_and_is_revalidated(self) -> None:
        class FakeResponse:
            def __init__(self, value: object) -> None:
                self.content = json.dumps(
                    {"choices": [{"message": {"content": json.dumps(value)}}]}
                ).encode("utf-8")

            def __enter__(self) -> FakeResponse:
                return self

            def __exit__(self, *_: object) -> None:
                return None

            def read(self, *_: object) -> bytes:
                return self.content

        invalid_response = {
            **self.valid_response,
            "evidence": [
                {
                    "paragraph_id": 8,
                    "rationale": "Responde directamente.",
                }
            ],
        }
        model_response = {
            **self.valid_response,
            "evidence": [
                {
                    "paragraph_id": 0,
                    "rationale": "Confirma a reapertura.",
                }
            ],
        }
        expected_response = {
            **self.valid_response,
            "evidence": [
                {
                    "excerpt": self.article_text.split("\n\n")[0],
                    "rationale": "Confirma a reapertura.",
                }
            ],
        }
        calls: list[dict[str, object]] = []

        def fake_urlopen(request, timeout):
            payload = json.loads(request.data)
            calls.append(payload)
            content = invalid_response if len(calls) == 1 else model_response
            return FakeResponse(content)

        client = LocalJudgeClient()
        client.process = SimpleNamespace()
        client.port = 12345
        with patch("evaluation.judge.client.urlopen", side_effect=fake_urlopen):
            result = client.judge(
                query={
                    "text": "¿Se reabrió la ponte?",
                    "relevance_rubric": "Relevante si confirma la reapertura.",
                },
                article_text=self.article_text,
                approaches=[{"approach_id": "context", "label": "contexto"}],
            )
        self.assertEqual(result, expected_response)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]["max_tokens"], CHAT_COMPLETION_SETTINGS["max_tokens"])
        self.assertEqual(
            calls[1]["max_tokens"],
            RETRY_CHAT_COMPLETION_SETTINGS["max_tokens"],
        )
        self.assertNotIn("context_size", calls[0])
        self.assertNotIn("reasoning", calls[0])
        self.assertIn("validación", calls[1]["messages"][-1]["content"])


class JudgmentMatrixTests(unittest.TestCase):
    @staticmethod
    def sample_data() -> dict[str, object]:
        return {
            "snapshot_id": "sha256:snapshot",
            "queries": [
                {
                    "query_id": "query",
                    "text": "¿Se reabrió la ponte?",
                    "relevance_rubric": "Relevante si confirma la reapertura.",
                }
            ],
            "articles": {
                "article-a": {
                    "id": "article-a",
                    "sha256": "sha256:article-a",
                    "text": "A noticia informa que a ponte foi reaberta.",
                },
                "article-b": {
                    "id": "article-b",
                    "sha256": "sha256:article-b",
                    "text": "O concello anunciou unha festa local.",
                },
            },
            "eligible_article_ids": ["article-a", "article-b"],
            "query_coverage": {"query_count": 1},
        }

    def test_partial_run_is_explicit_and_resume_uses_cache(self) -> None:
        approaches = [{"approach_id": "context", "label": "contexto"}]
        inference_calls: list[str] = []

        def infer(*, query, article_text, approaches):
            inference_calls.append(article_text)
            if "ponte" in article_text:
                return {
                    "relevance": 1,
                    "approaches": ["context"],
                    "evidence": [
                        {
                            "excerpt": "a ponte foi reaberta",
                            "rationale": "Confirma a reapertura.",
                        }
                    ],
                    "rationale": "Responde á consulta.",
                }
            return {
                "relevance": 0,
                "approaches": [],
                "evidence": [],
                "rationale": "O artigo trata doutro asunto.",
            }

        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            cache_path = root / "cache.jsonl"
            output_path = root / "judgments-ai.json"
            partial = run_judgment_matrix(
                self.sample_data(),
                approaches=approaches,
                infer=infer,
                cache_path=cache_path,
                output_path=output_path,
                pair_limit=1,
            )
            self.assertEqual(partial["status"], "partial")
            self.assertEqual(partial["reviewed_pair_count"], 1)
            partial_judgments = partial["judgments"]
            self.assertEqual(
                sum(item["review_status"] == "unreviewed" for item in partial_judgments),
                1,
            )
            provenance = partial_judgments[0]["review_provenance"]
            self.assertEqual(provenance["article_sha256"], "sha256:article-a")
            self.assertTrue(provenance["query_sha256"])

            complete = run_judgment_matrix(
                self.sample_data(),
                approaches=approaches,
                infer=infer,
                cache_path=cache_path,
                output_path=output_path,
            )
            self.assertEqual(complete["status"], "complete")
            self.assertEqual(complete["reviewed_pair_count"], 2)
            self.assertEqual(len(inference_calls), 2)

            run_judgment_matrix(
                self.sample_data(),
                approaches=approaches,
                infer=infer,
                cache_path=cache_path,
                output_path=output_path,
            )
            self.assertEqual(len(inference_calls), 2)
            persisted = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(persisted["status"], "complete")

    def test_cache_key_includes_approach_labels(self) -> None:
        query = {
            "query_id": "query",
            "text": "query text",
            "relevance_rubric": "rubric",
        }
        article = {
            "id": "article",
            "sha256": "sha256:article",
        }
        base = {
            "snapshot_id": "snapshot",
            "query": query,
            "article": article,
        }
        first = _cache_key(
            **base,
            approaches=[{"approach_id": "context", "label": "contexto"}],
        )
        changed_label = _cache_key(
            **base,
            approaches=[{"approach_id": "context", "label": "antecedentes"}],
        )
        self.assertNotEqual(first, changed_label)

    def test_invalid_cache_json_fails_explicitly(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            cache_path = Path(temporary_directory) / "cache.jsonl"
            cache_path.write_text('{"cache_key":\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid judge cache JSON"):
                run_judgment_matrix(
                    self.sample_data(),
                    approaches=[{"approach_id": "context", "label": "contexto"}],
                    infer=lambda **_: self.fail("inference should not start"),
                    cache_path=cache_path,
                    output_path=Path(temporary_directory) / "matrix.json",
                )

    def test_inference_error_propagates_and_keeps_pair_unreviewed(self) -> None:
        def fail_inference(**_: object) -> dict[str, object]:
            raise RuntimeError("inference failed")

        with TemporaryDirectory() as temporary_directory:
            output_path = Path(temporary_directory) / "matrix.json"
            with self.assertRaisesRegex(RuntimeError, "inference failed"):
                run_judgment_matrix(
                    self.sample_data(),
                    approaches=[{"approach_id": "context", "label": "contexto"}],
                    infer=fail_inference,
                    cache_path=Path(temporary_directory) / "cache.jsonl",
                    output_path=output_path,
                    pair_limit=1,
                )
            persisted = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(persisted["status"], "partial")
            self.assertEqual(persisted["reviewed_pair_count"], 0)
            self.assertEqual(
                persisted["judgments"][0]["review_status"],
                "unreviewed",
            )


if __name__ == "__main__":
    unittest.main()
