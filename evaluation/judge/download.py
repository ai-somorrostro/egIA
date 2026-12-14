"""Download and verify the pinned local Qwen3 judge checkpoint."""

from __future__ import annotations

import hashlib
from pathlib import Path

from huggingface_hub import hf_hub_download

from evaluation.judge.config import (
    MODEL_FILENAME,
    MODEL_PATH,
    MODEL_REPOSITORY,
    MODEL_REVISION,
    MODEL_SHA256,
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as model_file:
        for chunk in iter(lambda: model_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_checkpoint() -> Path:
    path = Path(
        hf_hub_download(
            repo_id=MODEL_REPOSITORY,
            filename=MODEL_FILENAME,
            revision=MODEL_REVISION,
            cache_dir=MODEL_PATH.parents[3],
            token=False,
        )
    )
    digest = sha256_file(path)
    if digest != MODEL_SHA256:
        raise ValueError(
            f"Judge checkpoint SHA-256 mismatch: expected {MODEL_SHA256}, got {digest}"
        )
    print(
        f"verified {MODEL_REPOSITORY}@{MODEL_REVISION} {MODEL_FILENAME} "
        f"{path.stat().st_size} bytes sha256:{digest}"
    )
    return path


def main() -> None:
    download_checkpoint()


if __name__ == "__main__":
    main()
