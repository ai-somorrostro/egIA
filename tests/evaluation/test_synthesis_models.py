from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from evaluation.synthesis.contracts import text_hash
from evaluation.synthesis.dataset import PROJECT_ROOT
from evaluation.synthesis.models import (
    GRANITE_FILES, SPECS, _metadata, _native_metadata, _weight_records, check_authorization,
    prepare_model, resolve_manifest, verify_artifact,
)
from evaluation.synthesis.smoke import _gpu_memory_mib


class ModelPreparationTests(unittest.TestCase):
    def test_selected_candidates_match_manifest_and_exclude_llamas(self) -> None:
        manifest_path = PROJECT_ROOT / "evaluation/synthesis/models.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        selected = {spec.profile_id for spec in SPECS if spec.role == "candidate"}
        recorded = {
            profile["profile_id"] for profile in manifest["profiles"]
            if profile["role"] == "candidate"
        }
        self.assertEqual(selected, {"smollm2", "qwen25", "granite", "bolt"})
        self.assertEqual(recorded, selected)

    def test_bolt_other_license_requires_matching_named_license(self) -> None:
        spec = next(spec for spec in SPECS if spec.profile_id == "bolt")
        response = {
            "sha": spec.revision,
            "cardData": {"license": "other", "license_name": "openmdw-1.1"},
        }
        with patch("evaluation.synthesis.models.urlopen") as request:
            request.return_value.__enter__.return_value = object()
            with patch("evaluation.synthesis.models.json.load", return_value=response):
                self.assertEqual(_metadata(spec), response)
                response["cardData"]["license_name"] = "different"
                with self.assertRaisesRegex(ValueError, "license differs"):
                    _metadata(spec)

    def test_granite_preparation_uses_sharded_weights_and_native_template(self) -> None:
        spec = next(spec for spec in SPECS if spec.profile_id == "granite")
        weights = [
            {"rfilename": "model-00001-of-00002.safetensors", "lfs": {"sha256": text_hash("one"), "size": 1}},
            {"rfilename": "model-00002-of-00002.safetensors", "lfs": {"sha256": text_hash("two"), "size": 2}},
        ]
        records = _weight_records(spec, {"siblings": weights})
        self.assertEqual({record["filename"] for record in records}, {weight["rfilename"] for weight in weights})
        self.assertIn("model.safetensors.index.json", GRANITE_FILES)
        self.assertIn("chat_template.jinja", GRANITE_FILES)
        with TemporaryDirectory() as temporary, patch("evaluation.synthesis.models.CACHE", Path(temporary)):
            spec.snapshot.mkdir(parents=True)
            (spec.snapshot / "config.json").write_text(json.dumps({
                "torch_dtype": "bfloat16", "architectures": ["GraniteForCausalLM"],
                "max_position_embeddings": 131072,
            }))
            (spec.snapshot / "tokenizer_config.json").write_text("{}")
            (spec.snapshot / "chat_template.jinja").write_text("template")
            native = _native_metadata(spec)
        self.assertEqual(native["chat_template"], "template")
        self.assertEqual(native["template_source"], "chat_template.jinja")

    def test_manifest_resolver_does_not_fetch_excluded_models(self) -> None:
        selected = next(spec for spec in SPECS if spec.profile_id == "qwen25")
        excluded = next(spec for spec in SPECS if spec.profile_id == "llama3")
        with TemporaryDirectory() as temporary:
            server = Path(temporary) / "server"
            server.write_bytes(b"server")
            with (
                patch("evaluation.synthesis.models.SPECS", (excluded, selected)),
                patch("evaluation.synthesis.models.TRANSFORMERS_PYTHON", Path(sys.executable)),
                patch("evaluation.synthesis.models.LLAMA_SERVER", server),
                patch("evaluation.synthesis.models.harrier_environment", return_value={}),
                patch("evaluation.synthesis.models.subprocess.run", return_value=SimpleNamespace(
                    stdout="aa631e031", stderr="",
                )),
                patch("evaluation.synthesis.models.importlib.metadata.version", return_value="test"),
                patch("evaluation.synthesis.models._metadata", return_value={}) as metadata,
                patch("evaluation.synthesis.models._weight_records", return_value=[
                    {"filename": "model.gguf", "sha256": text_hash("model")},
                ]),
                patch("evaluation.synthesis.models.verify_artifact"),
                patch("evaluation.synthesis.models._native_metadata", return_value={}),
            ):
                result = resolve_manifest(accept_gemma_terms=False)
        metadata.assert_called_once_with(selected)
        self.assertEqual([profile["profile_id"] for profile in result["profiles"]], ["qwen25"])

    def test_artifact_hash_mismatch_is_explicit_and_never_replaces_file(self) -> None:
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "model.gguf"
            path.write_text("model", encoding="utf-8")
            verify_artifact(path, text_hash("model"))
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                verify_artifact(path, text_hash("different"))
            self.assertEqual(path.read_text(), "model")

    def test_access_and_pending_terms_block_before_network_or_download(self) -> None:
        selected = [spec for spec in SPECS if spec.access_blocked or spec.license == "gemma"]
        with patch("evaluation.synthesis.models._metadata") as metadata:
            for spec in selected:
                with self.subTest(profile=spec.profile_id), self.assertRaises(PermissionError):
                    prepare_model(spec, accept_gemma_terms=False)
            metadata.assert_not_called()

    def test_model_cache_inside_repository_is_rejected(self) -> None:
        spec = next(spec for spec in SPECS if spec.profile_id == "smollm2")
        with patch("evaluation.synthesis.models.CACHE", PROJECT_ROOT / "not-created"):
            with self.assertRaisesRegex(ValueError, "outside the repository"):
                check_authorization(spec, accept_gemma_terms=False)

    def test_gpu_observation_filters_to_owned_server_and_reports_missing_pid(self) -> None:
        with patch(
            "evaluation.synthesis.smoke.subprocess.run",
            return_value=SimpleNamespace(stdout="111, 20000\n222, 1500\n"),
        ) as query:
            self.assertEqual(_gpu_memory_mib(222), 1500)
            self.assertEqual(query.call_args.args[0][0], "nvidia-smi")
            with self.assertRaisesRegex(RuntimeError, "owned server PID"):
                _gpu_memory_mib(333)


if __name__ == "__main__":
    unittest.main()
