"""Pinned local runtime locations and candidate metadata."""

from __future__ import annotations

import os
from pathlib import Path

CACHE_ROOT = Path.home() / ".cache" / "egia-embeddings"
HF_HOME = CACHE_ROOT / "huggingface"
MODEL_SPECS = {
    "nomic": {
        "revision": "1066b6599d099fbb93dfcb64f9c37a7c9e503e85",
        "code_revision": "7710840340a098cfb869c4f65e87cf2b1b70caca",
        "snapshot": HF_HOME
        / "models--nomic-ai--nomic-embed-text-v2-moe"
        / "snapshots/1066b6599d099fbb93dfcb64f9c37a7c9e503e85",
        "python": CACHE_ROOT / "venvs/nomic/bin/python",
        "dimensions": 768,
        "max_tokens": 512,
        "batch_size": 8,
        "precision": "checkpoint default",
    },
    "f2llm": {
        "revision": "2f1beedbb8dca5318a76dce6e33576aff8cc6e98",
        "snapshot": HF_HOME
        / "models--codefuse-ai--F2LLM-v2-8B"
        / "snapshots/2f1beedbb8dca5318a76dce6e33576aff8cc6e98",
        "python": CACHE_ROOT / "venvs/f2llm/bin/python",
        "dimensions": 4096,
        "max_tokens": 8192,
        "batch_size": 4,
        "precision": "bfloat16",
    },
    "nemotron": {
        "revision": "781e779ee4ca9c2d2a4f38321993556baeab49a1",
        "snapshot": HF_HOME
        / "models--nvidia--Nemotron-3.5-Embed-8B-BF16"
        / "snapshots/781e779ee4ca9c2d2a4f38321993556baeab49a1",
        "python": CACHE_ROOT / "venvs/nemotron-vllm/bin/python",
        "dimensions": 4096,
        "max_tokens": 1024,
        "batch_size": 4,
        "precision": "bfloat16",
    },
    "harrier": {
        "revision": "848ea1b5d15ec95c1dd8dd1c4368b5cd940f0030",
        "runtime_revision": "aa631e031e8043809cc9e79ad0a1488dcd80c4db",
        "model": HF_HOME
        / "models--IntezraInc--harrier-oss-v1-27b-GGUF"
        / "snapshots/848ea1b5d15ec95c1dd8dd1c4368b5cd940f0030/harrier-27b-Q6_K.gguf",
        "server": CACHE_ROOT / "build/llama-cpp-cuda129/bin/llama-server",
        "cuda_prefix": CACHE_ROOT / "venvs/harrier-cuda129-cf",
        "build_site": CACHE_ROOT / "venvs/harrier-build/lib/python3.12/site-packages/nvidia",
        "dimensions": 5376,
        "max_tokens": 32768,
        "batch_size": 4,
        "precision": "Q6_K",
    },
}


def harrier_environment() -> dict[str, str]:
    spec = MODEL_SPECS["harrier"]
    cuda_lib = Path(spec["cuda_prefix"]) / "targets/x86_64-linux/lib"
    site = Path(spec["build_site"])
    library_path = ":".join(
        str(path)
        for path in (cuda_lib, site / "cublas/lib", site / "cuda_runtime/lib")
    )
    existing = os.environ.get("LD_LIBRARY_PATH")
    if existing:
        library_path += f":{existing}"
    return {**os.environ, "LD_LIBRARY_PATH": library_path}
