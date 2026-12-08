"""Pinned primary reviewer artifact; access is subject to Gemma's terms."""

from pathlib import Path

from evaluation.judge.client import LLAMA_CPP_REVISION, LocalServerProfile
from evaluation.judge.config import LLAMA_SERVER

REPOSITORY = "bartowski/google_gemma-3-12b-it-GGUF"
REVISION = "648e3a36a77c8a9f12d86e741f9dcb9089c769c4"
FILENAME = "google_gemma-3-12b-it-Q6_K.gguf"
SHA256 = "a1385c0fd73b8fcb560bf55f9e1870346292a096476a2b9372aa04bd0aeae1d0"
SIZE_BYTES = 9660608544
BASE_MODEL = "google/gemma-3-12b-it"
LICENSE_URL = "https://gemma.ai/resources/terms/"
MODEL_PATH = (
    Path.home()
    / ".cache/egia-synthesis/huggingface"
    / f"models--{REPOSITORY.replace('/', '--')}"
    / "snapshots"
    / REVISION
    / FILENAME
)
PROFILE = LocalServerProfile(MODEL_PATH, LLAMA_SERVER, 16384)
MODEL_VERSION = f"{REPOSITORY}@{REVISION}/{FILENAME}"
RUNTIME_VERSION = f"llama.cpp@{LLAMA_CPP_REVISION}"
