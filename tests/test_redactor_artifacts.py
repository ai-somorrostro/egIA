import hashlib
import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from huggingface_hub.errors import LocalEntryNotFoundError


MODULE_PATH = Path(__file__).resolve().parents[1] / "docker/redactor/serve.py"
SPEC = importlib.util.spec_from_file_location("redactor_serve", MODULE_PATH)
serve = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(serve)


class RedactorArtifactsTests(unittest.TestCase):
    def test_empty_cache_downloads_pinned_files_and_reuses_them_offline(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            calls = []

            def download(**kwargs):
                calls.append(kwargs)
                path = root / kwargs["revision"] / kwargs["filename"]
                if kwargs.get("local_files_only") and not path.is_file():
                    raise LocalEntryNotFoundError("missing")
                if not kwargs.get("local_files_only"):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"fixture")
                return str(path)

            digest = hashlib.sha256(b"fixture").hexdigest()
            with patch.object(serve, "MODEL_SHA256", digest), patch.object(
                serve, "hf_hub_download", side_effect=download
            ):
                model, tokenizer = serve.prepare()
                self.assertEqual(model.read_bytes(), b"fixture")
                self.assertEqual(tokenizer.name, serve.TOKENIZER_REVISION)
                self.assertTrue(all(call["token"] is False for call in calls))
                self.assertEqual(
                    {(call["repo_id"], call["revision"]) for call in calls},
                    {
                        (serve.MODEL_REPOSITORY, serve.MODEL_REVISION),
                        (serve.TOKENIZER_REPOSITORY, serve.TOKENIZER_REVISION),
                    },
                )
                calls.clear()
                serve.prepare()
                self.assertTrue(all(call.get("local_files_only") for call in calls))
                self.assertEqual(len(calls), 1 + len(serve.TOKENIZER_FILES))

    def test_download_failure_is_reported(self):
        with patch.object(
            serve,
            "hf_hub_download",
            side_effect=[LocalEntryNotFoundError("missing"), ConnectionError("offline")],
        ):
            with self.assertRaisesRegex(ConnectionError, "offline"):
                serve.prepare()

    def test_corrupt_cached_model_is_not_replaced(self):
        with TemporaryDirectory() as temporary:
            model = Path(temporary) / serve.MODEL_FILE
            model.write_bytes(b"corrupt")
            with patch.object(serve, "hf_hub_download", return_value=str(model)) as download:
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    serve.prepare()
            self.assertEqual(model.read_bytes(), b"corrupt")
            download.assert_called_once()


if __name__ == "__main__":
    unittest.main()
