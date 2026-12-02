"""Pinned local LLM judge checkpoint and runtime settings."""

from pathlib import Path

MODEL_REPOSITORY = "Qwen/Qwen3-8B-GGUF"
MODEL_REVISION = "6cfbfc7d8ab95bf485c79fcc40be60930d5b4c8c"
MODEL_FILENAME = "Qwen3-8B-Q6_K.gguf"
MODEL_SHA256 = "cb042ccd76795a8830d6be6bd4165245847cc68e41797b13bd61aed4c2cfbce6"

CACHE_ROOT = Path.home() / ".cache" / "egia-judge"
HF_HOME = CACHE_ROOT / "huggingface"
MODEL_PATH = (
    HF_HOME
    / f"models--{MODEL_REPOSITORY.replace('/', '--')}"
    / "snapshots"
    / MODEL_REVISION
    / MODEL_FILENAME
)
LLAMA_SERVER = (
    Path.home()
    / ".cache/egia-embeddings/build/llama-cpp-cuda129/bin/llama-server"
)
CONTEXT_SIZE = 32768
MAX_OUTPUT_TOKENS = 512
RETRY_MAX_OUTPUT_TOKENS = 4096
TEMPERATURE = 0.7
TOP_P = 0.8
TOP_K = 20
PRESENCE_PENALTY = 1.5
SEED = 42
