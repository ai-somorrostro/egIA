from __future__ import annotations

import signal
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from evaluation.judge.client import LocalJudgeClient, LocalServerProfile
from evaluation.judge.config import CONTEXT_SIZE, LLAMA_SERVER, MODEL_PATH
from evaluation.synthesis.smoke import _gguf, _transformers, main as smoke_main


class LocalServerProfileTests(unittest.TestCase):
    def test_default_profile_preserves_relevance_configuration(self) -> None:
        self.assertEqual(
            LocalJudgeClient().profile,
            LocalServerProfile(MODEL_PATH, LLAMA_SERVER, CONTEXT_SIZE),
        )

    def test_custom_model_uses_loopback_and_closes_only_its_process(self) -> None:
        with TemporaryDirectory() as temporary:
            model = Path(temporary) / "model.gguf"
            server = Path(temporary) / "llama-server"
            model.touch()
            server.touch()
            process = MagicMock()
            process.poll.return_value = None
            with (
                patch("evaluation.judge.client.subprocess.Popen", return_value=process) as start,
                patch("evaluation.judge.client.urlopen", return_value=MagicMock()) as health,
            ):
                with LocalJudgeClient(profile=LocalServerProfile(model, server, 4096)) as client:
                    port = client.port
                    arguments = start.call_args.args[0]
                    self.assertEqual(arguments[0], str(server))
                    self.assertEqual(arguments[arguments.index("--model") + 1], str(model))
                    self.assertEqual(arguments[arguments.index("--host") + 1], "127.0.0.1")
                    self.assertEqual(arguments[arguments.index("--ctx-size") + 1], "4096")
                    health.assert_called_once_with(f"http://127.0.0.1:{port}/health", timeout=2)
                self.assertIsNone(client.process)
            process.send_signal.assert_called_once_with(signal.SIGTERM)
            process.wait.assert_called_once_with(timeout=60)

    def test_health_failure_closes_started_process(self) -> None:
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "present"
            path.touch()
            process = MagicMock()
            process.poll.return_value = None
            with (
                patch("evaluation.judge.client.subprocess.Popen", return_value=process),
                patch("evaluation.judge.client.urlopen", side_effect=URLError("unavailable")),
                patch("evaluation.judge.client.time.sleep", side_effect=RuntimeError("stop check")),
            ):
                client = LocalJudgeClient(profile=LocalServerProfile(path, path, 4096))
                with self.assertRaisesRegex(RuntimeError, "stop check"):
                    client.__enter__()
                self.assertIsNone(client.process)
                self.assertIsNone(client.log)
            process.send_signal.assert_called_once_with(signal.SIGTERM)


class SmokeRuntimeTests(unittest.TestCase):
    def test_transformers_clears_own_cache_after_model_load_failure(self) -> None:
        torch = MagicMock()
        torch.cuda.is_available.return_value = True
        transformers = MagicMock()
        transformers.AutoModelForCausalLM.from_pretrained.side_effect = RuntimeError("load failed")
        with (
            patch.dict(sys.modules, {"torch": torch, "transformers": transformers}),
            patch("evaluation.synthesis.smoke.TRANSFORMERS_PYTHON", Path(sys.executable)),
        ):
            with self.assertRaisesRegex(RuntimeError, "load failed"):
                _transformers({"snapshot_path": "/model"}, [{"role": "user", "content": "test"}])
        torch.cuda.empty_cache.assert_called_once()

    def test_smoke_uses_explicit_manifest(self) -> None:
        with TemporaryDirectory() as temporary:
            manifest = Path(temporary) / "manifest.json"
            output = Path(temporary) / "result.json"
            with (
                patch.object(sys, "argv", ["smoke", "granite", "--manifest", str(manifest), "--output", str(output)]),
                patch("evaluation.synthesis.smoke.preflight_profile", return_value={"format": "transformers"}) as preflight,
                patch("evaluation.synthesis.smoke._transformers", return_value={"text": "listo", "finish_reason": "stop"}),
                patch("evaluation.synthesis.smoke.atomic_write_json") as write,
                patch("builtins.print"),
            ):
                smoke_main()
            preflight.assert_called_once_with("granite", accept_gemma_terms=False, manifest_path=manifest)
            write.assert_called_once()

    def test_native_runtimes_use_greedy_settings_and_enforce_budget(self) -> None:
        messages = [{"role": "system", "content": "regla"}, {"role": "user", "content": "pregunta"}]
        torch = MagicMock()
        torch.__version__ = "test"
        torch.cuda.is_available.return_value = True
        torch.inference_mode.return_value.__enter__.return_value = None
        tokenizer = MagicMock()
        inputs = MagicMock()
        inputs.to.return_value = {"input_ids": MagicMock(shape=(1, 3))}
        tokenizer.apply_chat_template.return_value = inputs
        tokenizer.decode.return_value = "respuesta"
        model = MagicMock()
        model.eval.return_value = model
        model.generation_config.eos_token_id = 9
        generated = MagicMock()
        generated.__getitem__.return_value = MagicMock(tolist=MagicMock(return_value=[4, 9]))
        model.generate.return_value = generated
        transformers = MagicMock()
        transformers.AutoTokenizer.from_pretrained.return_value = tokenizer
        transformers.AutoModelForCausalLM.from_pretrained.return_value = model
        with (
            patch.dict(sys.modules, {"torch": torch, "transformers": transformers}),
            patch("evaluation.synthesis.smoke.TRANSFORMERS_PYTHON", Path(sys.executable)),
            patch("evaluation.synthesis.smoke.importlib.metadata.version", return_value="test"),
        ):
            result = _transformers({"snapshot_path": "/model"}, messages, max_output_tokens=2, context_size=5)
            self.assertEqual(result["text"], "respuesta")
            tokenizer.apply_chat_template.assert_called_once_with(
                messages, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt",
            )
            self.assertFalse(model.generate.call_args.kwargs["do_sample"])
            self.assertEqual(model.generate.call_args.kwargs["num_beams"], 1)
            self.assertEqual(model.generate.call_args.kwargs["repetition_penalty"], 1.0)
            _transformers(
                {"snapshot_path": "/model", "profile_id": "granite"}, messages,
                max_output_tokens=2, context_size=5,
            )
            self.assertIs(tokenizer.apply_chat_template.call_args.kwargs["enable_thinking"], False)
            with self.assertRaisesRegex(ValueError, "exceed"):
                _transformers({"snapshot_path": "/model"}, messages, max_output_tokens=3, context_size=5)

        client = MagicMock()
        client.port = 12345
        client.process.pid = 42
        client.__enter__.return_value = client
        response = MagicMock()
        response.__enter__.return_value = response
        completion = {"choices": [{"message": {"content": "respuesta"}, "finish_reason": "stop"}]}
        profile = {"weights": [{"filename": "model.gguf"}], "snapshot_path": "/model", "repository": "candidate"}
        with (
            patch("evaluation.synthesis.smoke.LocalJudgeClient", return_value=client),
            patch("evaluation.synthesis.smoke._gpu_memory_mib", return_value=1),
            patch("evaluation.synthesis.context.llama_server_counter", return_value=lambda _: 3) as counter,
            patch("evaluation.synthesis.smoke.urlopen", return_value=response) as urlopen,
            patch("evaluation.synthesis.smoke.json.load", return_value=completion),
        ):
            _gguf(profile, messages, max_output_tokens=2, context_size=5, enforce_budget=True)
            payload = json.loads(urlopen.call_args.args[0].data)
            self.assertEqual(payload["messages"], messages)
            self.assertEqual(payload["temperature"], 0.0)
            self.assertEqual(payload["max_tokens"], 2)
            self.assertEqual(payload["repeat_penalty"], 1.0)
            self.assertNotIn("tools", payload)
            _gguf({**profile, "profile_id": "bolt"}, messages, max_output_tokens=2, context_size=5, enforce_budget=True)
            payload = json.loads(urlopen.call_args.args[0].data)
            self.assertEqual(payload["chat_template_kwargs"], {"enable_thinking": False})
            counter.assert_called_with(client.port, enable_thinking=False)
            with self.assertRaisesRegex(ValueError, "exceed"):
                _gguf(profile, messages, max_output_tokens=3, context_size=5, enforce_budget=True)


if __name__ == "__main__":
    unittest.main()
