"""Download pinned embedding checkpoints and verify their LFS SHA-256 digests."""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
from typing import NamedTuple

from huggingface_hub import snapshot_download


class Checkpoint(NamedTuple):
    repo_id: str
    revision: str
    files: dict[str, str]
    allow_patterns: tuple[str, ...]
    code_repo: str | None = None
    code_revision: str | None = None


CHECKPOINTS = {
    "nomic": Checkpoint(
        repo_id="nomic-ai/nomic-embed-text-v2-moe",
        revision="1066b6599d099fbb93dfcb64f9c37a7c9e503e85",
        files={
            "model.safetensors": (
                "097012b27af76d80af74fed4bc2ccc9091245286f776adf03ad1758a24ade9a0"
            )
        },
        allow_patterns=("*.json", "*.model", "*.safetensors", "*.txt"),
        code_repo="nomic-ai/nomic-bert-2048",
        code_revision="7710840340a098cfb869c4f65e87cf2b1b70caca",
    ),
    "nemotron": Checkpoint(
        repo_id="nvidia/Nemotron-3.5-Embed-8B-BF16",
        revision="781e779ee4ca9c2d2a4f38321993556baeab49a1",
        files={
            "model-00001-of-00004.safetensors": (
                "ff109302de487b8f876e96df935c76c0445ee6a7d41c710e86829af0809d9f0f"
            ),
            "model-00002-of-00004.safetensors": (
                "a1389777201608a2cf471d44621390e0e52a582b5860a2e03f845dc88266fb82"
            ),
            "model-00003-of-00004.safetensors": (
                "a13f09bade45a923e8a8802c8efa4af5c78f9d30b79cc2122193c52b21b01d3c"
            ),
            "model-00004-of-00004.safetensors": (
                "9939bcaed29ca11ef784296e2bcac01a8f3be27eaad30aec089706d66c11decc"
            ),
        },
        allow_patterns=("*.json", "*.jinja", "*.safetensors"),
    ),
    "f2llm": Checkpoint(
        repo_id="codefuse-ai/F2LLM-v2-8B",
        revision="2f1beedbb8dca5318a76dce6e33576aff8cc6e98",
        files={
            "model-00001-of-00004.safetensors": (
                "8edba741b51293ed1cd4b468d40d7218aee4c5c8e0a93f41f1d82b5ff844e9ef"
            ),
            "model-00002-of-00004.safetensors": (
                "920a997f1b69d859d206391353ab60ed1b3bd636afa172c0f5c4b62f336e2b09"
            ),
            "model-00003-of-00004.safetensors": (
                "76d3535bd3374e92c4ddd45afb1336c466eb82eae3a3394c9395e5178b1e27a5"
            ),
            "model-00004-of-00004.safetensors": (
                "09a485ac37980bed24d32f5c32c2b3cd82373a17acde16ac439749e0a878b99e"
            ),
        },
        allow_patterns=("*.json", "*.safetensors", "*.txt"),
    ),
    "harrier": Checkpoint(
        repo_id="IntezraInc/harrier-oss-v1-27b-GGUF",
        revision="848ea1b5d15ec95c1dd8dd1c4368b5cd940f0030",
        files={
            "harrier-27b-Q6_K.gguf": (
                "eafea4b0b67dfe958fe549f330eb4ef74023f03d22dfc6120dea94281bf4acd4"
            )
        },
        allow_patterns=("harrier-27b-Q6_K.gguf",),
    ),
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as model_file:
        for chunk in iter(lambda: model_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_checkpoint(
    name: str, checkpoint: Checkpoint, cache_dir: Path
) -> None:
    snapshot = Path(
        snapshot_download(
            repo_id=checkpoint.repo_id,
            revision=checkpoint.revision,
            allow_patterns=list(checkpoint.allow_patterns),
            cache_dir=cache_dir,
            token=False,
        )
    )
    for relative_path, expected_digest in checkpoint.files.items():
        file_path = snapshot / relative_path
        if not file_path.is_file():
            raise FileNotFoundError(f"{name}: expected checkpoint file missing: {file_path}")
        actual_digest = sha256_file(file_path)
        if actual_digest != expected_digest:
            raise ValueError(
                f"{name}: SHA-256 mismatch for {relative_path}: "
                f"expected {expected_digest}, got {actual_digest}"
            )
        print(
            f"verified {name} {checkpoint.revision} {relative_path} "
            f"{file_path.stat().st_size} bytes sha256:{actual_digest}"
        )

    if checkpoint.code_repo and checkpoint.code_revision:
        code_snapshot = Path(
            snapshot_download(
                repo_id=checkpoint.code_repo,
                revision=checkpoint.code_revision,
                allow_patterns=["*.py"],
                cache_dir=cache_dir,
                token=False,
            )
        )
        for filename in (
            "configuration_hf_nomic_bert.py",
            "modeling_hf_nomic_bert.py",
        ):
            if not (code_snapshot / filename).is_file():
                raise FileNotFoundError(
                    f"{name}: pinned remote-code file missing: {code_snapshot / filename}"
                )
        print(
            f"pinned remote code {checkpoint.code_repo}@{checkpoint.code_revision}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "model",
        choices=[*CHECKPOINTS, "all"],
        help="Checkpoint to download, or all public checkpoints",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path(
            os.environ.get(
                "HF_HOME",
                Path.home() / ".cache" / "egia-embeddings" / "huggingface",
            )
        ),
        help="Hugging Face cache directory (default: outside the repository)",
    )
    args = parser.parse_args()
    args.cache_dir.mkdir(parents=True, exist_ok=True)

    selected = CHECKPOINTS if args.model == "all" else {args.model: CHECKPOINTS[args.model]}
    for name, checkpoint in selected.items():
        download_checkpoint(name, checkpoint, args.cache_dir)


if __name__ == "__main__":
    main()
