"""Prepare the pinned Qwen artifacts and start the inference server."""

import hashlib
import os
import sys
from pathlib import Path

from huggingface_hub import hf_hub_download
from huggingface_hub.errors import LocalEntryNotFoundError

MODEL_REPOSITORY = "Qwen/Qwen2.5-1.5B-Instruct-GGUF"
MODEL_REVISION = "91cad51170dc346986eccefdc2dd33a9da36ead9"
MODEL_FILE = "qwen2.5-1.5b-instruct-q6_k.gguf"
MODEL_SHA256 = "e16d94f3b1eb243f6f6be9eee51090ef5dfd741324394fd5b6e0e425c33df5c7"
TOKENIZER_REPOSITORY = "Qwen/Qwen2.5-1.5B-Instruct"
TOKENIZER_REVISION = "989aa7980e4cf806f80c7fef2b1adb7bc71aa306"
TOKENIZER_FILES = (
    "config.json",
    "generation_config.json",
    "merges.txt",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.json",
)


def cached_file(repository: str, revision: str, filename: str) -> Path:
    options = {
        "repo_id": repository,
        "revision": revision,
        "filename": filename,
        "token": False,
    }
    try:
        return Path(hf_hub_download(**options, local_files_only=True))
    except LocalEntryNotFoundError:
        return Path(hf_hub_download(**options))


def prepare() -> tuple[Path, Path]:
    model = cached_file(MODEL_REPOSITORY, MODEL_REVISION, MODEL_FILE)
    with model.open("rb") as model_file:
        digest = hashlib.file_digest(model_file, "sha256").hexdigest()
    if digest != MODEL_SHA256:
        raise ValueError(f"SHA-256 mismatch for {MODEL_FILE}: {digest}")

    tokenizer_files = [
        cached_file(TOKENIZER_REPOSITORY, TOKENIZER_REVISION, filename)
        for filename in TOKENIZER_FILES
    ]
    tokenizer = tokenizer_files[0].parent
    if any(path.parent != tokenizer for path in tokenizer_files):
        raise ValueError("Tokenizer files do not share the pinned snapshot")
    return model, tokenizer


def main() -> None:
    model, tokenizer = prepare()
    os.execvp(
        "vllm",
        [
            "vllm",
            "serve",
            str(model),
            "--tokenizer",
            str(tokenizer),
            "--hf-config-path",
            str(tokenizer),
            *sys.argv[1:],
        ],
    )


if __name__ == "__main__":
    main()
