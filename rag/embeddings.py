"""vLLM OpenAI-compatible embedding client with Matryoshka truncation and L2 normalization."""

from __future__ import annotations

import math
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import requests

DEFAULT_VLLM_BASE_URL = "http://localhost:8000/v1"
DEFAULT_EMBEDDING_MODEL = "nvidia/Nemotron-3.5-Embed-8B-BF16"
DEFAULT_EMBEDDING_VERSION = "v1"
DEFAULT_EMBEDDING_DIMS = 1024
DEFAULT_EMBEDDING_BATCH_SIZE = 32


@dataclass(frozen=True, slots=True)
class EmbeddingConfig:
    """Runtime configuration for the vLLM embedding service."""

    base_url: str = DEFAULT_VLLM_BASE_URL
    model: str = DEFAULT_EMBEDDING_MODEL
    model_version: str = DEFAULT_EMBEDDING_VERSION
    dims: int = DEFAULT_EMBEDDING_DIMS
    batch_size: int = DEFAULT_EMBEDDING_BATCH_SIZE
    input_format: str = "prefix"
    send_dimensions_param: bool = False
    timeout_seconds: float = 120.0
    max_retries: int = 3
    api_key: str | None = None

    @classmethod
    def from_env(cls) -> EmbeddingConfig:
        dims_raw = os.getenv("EMBEDDING_DIMS") or str(DEFAULT_EMBEDDING_DIMS)
        batch_raw = os.getenv("EMBEDDING_BATCH_SIZE") or str(DEFAULT_EMBEDDING_BATCH_SIZE)
        timeout_raw = os.getenv("VLLM_TIMEOUT_SECONDS") or "120"
        send_dims = os.getenv("VLLM_SEND_DIMENSIONS", "false").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        return cls(
            base_url=(os.getenv("VLLM_BASE_URL") or DEFAULT_VLLM_BASE_URL).strip(),
            model=(os.getenv("EMBEDDING_MODEL") or DEFAULT_EMBEDDING_MODEL).strip(),
            model_version=(
                os.getenv("EMBEDDING_MODEL_VERSION") or DEFAULT_EMBEDDING_VERSION
            ).strip(),
            dims=max(1, int(dims_raw)),
            batch_size=max(1, int(batch_raw)),
            input_format=(os.getenv("EMBEDDING_INPUT_FORMAT") or "prefix").strip().lower(),
            send_dimensions_param=send_dims,
            timeout_seconds=float(timeout_raw),
            api_key=os.getenv("VLLM_API_KEY") or None,
        )

    @property
    def embeddings_endpoint(self) -> str:
        base = self.base_url.rstrip("/")
        if base.endswith("/embeddings"):
            return base
        if base.endswith("/v1"):
            return f"{base}/embeddings"
        return f"{base}/v1/embeddings"


def truncate_and_normalize(vector: Sequence[float], dims: int = 1024) -> list[float]:
    """Slice a Matryoshka-capable embedding to ``dims`` and re-normalize L2."""
    if dims < 1:
        raise ValueError("dims must be positive")
    if len(vector) < dims:
        raise ValueError(
            f"Embedding vector has {len(vector)} dimensions, fewer than required {dims}"
        )

    sliced = [float(v) for v in vector[:dims]]
    if not all(math.isfinite(v) for v in sliced):
        raise ValueError("Embedding vector contains non-finite values")

    norm = math.sqrt(sum(v * v for v in sliced))
    if norm <= 0.0:
        raise ValueError("Embedding vector has zero L2 norm and cannot be normalized")

    return [v / norm for v in sliced]


def format_embedding_input(
    text: str,
    *,
    role: str = "passage",
    input_format: str = "prefix",
) -> str:
    """Format text according to Nemotron / vLLM input expectations."""
    if role not in {"passage", "query"}:
        raise ValueError(f"Unsupported embedding role: {role!r}")

    cleaned = text.strip()
    if input_format == "raw":
        return cleaned
    if input_format == "prefix":
        prefix = "query:" if role == "query" else "passage:"
        return f"{prefix} {cleaned}"
    if input_format == "nemotron_chat":
        prefix = "query:" if role == "query" else "passage:"
        return f"<s>[SYSTEM_PROMPT]{prefix}[/SYSTEM_PROMPT][INST]{cleaned}[/INST]"
    raise ValueError(f"Unsupported EMBEDDING_INPUT_FORMAT: {input_format!r}")


class VLLMEmbeddingClient:
    """HTTP client calling vLLM's OpenAI-compatible ``/v1/embeddings`` endpoint."""

    def __init__(
        self,
        config: EmbeddingConfig | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.config = config or EmbeddingConfig.from_env()
        self.session = session or requests.Session()

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def _post_batch(self, inputs: list[str]) -> list[list[float]]:
        payload: dict[str, Any] = {
            "model": self.config.model,
            "input": inputs,
        }
        if self.config.send_dimensions_param:
            payload["dimensions"] = self.config.dims

        last_exc: Exception | None = None
        for attempt in range(1, self.config.max_retries + 1):
            try:
                response = self.session.post(
                    self.config.embeddings_endpoint,
                    json=payload,
                    headers=self._headers(),
                    timeout=self.config.timeout_seconds,
                )
                if response.status_code in {429, 502, 503, 504}:
                    raise RuntimeError(
                        f"Transient vLLM HTTP {response.status_code}: {response.text[:300]}"
                    )
                response.raise_for_status()
                body = response.json()
                data = sorted(body["data"], key=lambda item: item["index"])
                if len(data) != len(inputs):
                    raise RuntimeError(
                        f"vLLM returned {len(data)} embeddings for {len(inputs)} inputs"
                    )
                return [
                    truncate_and_normalize(item["embedding"], dims=self.config.dims)
                    for item in data
                ]
            except (requests.RequestException, RuntimeError, KeyError, ValueError) as exc:
                last_exc = exc
                if attempt >= self.config.max_retries:
                    break
                time.sleep(min(2.0 ** (attempt - 1), 8.0))

        raise RuntimeError(f"vLLM embedding request failed: {last_exc}") from last_exc

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        role: str = "passage",
    ) -> list[list[float]]:
        """Embed a sequence of texts in batches and return normalized ``dims`` vectors."""
        if not texts:
            return []

        formatted = [
            format_embedding_input(
                text,
                role=role,
                input_format=self.config.input_format,
            )
            for text in texts
        ]
        vectors: list[list[float]] = []
        step = self.config.batch_size
        for start in range(0, len(formatted), step):
            batch = formatted[start : start + step]
            vectors.extend(self._post_batch(batch))
        return vectors
