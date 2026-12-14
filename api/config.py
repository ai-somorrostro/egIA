"""Typed runtime configuration for the egIA FastAPI service."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from rag.embeddings import EmbeddingConfig
from storage.elastic.sync import ElasticConfig
from storage.postgres.db import PostgresConfig

DEFAULT_LLM_BASE_URL = "http://localhost:8001/v1"
DEFAULT_LLM_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"
DEFAULT_FACT_CHECK_BASE_URL = "https://factchecktools.googleapis.com/v1alpha1"


def _parse_csv(raw: str | None, default: tuple[str, ...]) -> tuple[str, ...]:
    if not raw or not raw.strip():
        return default
    items = tuple(part.strip() for part in raw.split(",") if part.strip())
    return items or default


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


@dataclass(frozen=True, slots=True)
class LLMConfig:
    """Configuration for the local OpenAI-compatible synthesis LLM."""

    base_url: str = DEFAULT_LLM_BASE_URL
    model: str = DEFAULT_LLM_MODEL
    api_key: str | None = None
    timeout_seconds: float = 60.0
    max_tokens: int = 512
    temperature: float = 0.0
    seed: int = 42
    fallback_mode: str = "extractive"

    @classmethod
    def from_env(cls) -> LLMConfig:
        mode = (os.getenv("LLM_FALLBACK_MODE") or "extractive").strip().lower()
        if mode not in {"extractive", "error"}:
            mode = "extractive"
        return cls(
            base_url=(os.getenv("LLM_BASE_URL") or DEFAULT_LLM_BASE_URL).strip(),
            model=(os.getenv("LLM_MODEL") or DEFAULT_LLM_MODEL).strip(),
            api_key=os.getenv("LLM_API_KEY") or None,
            timeout_seconds=max(1.0, float(os.getenv("LLM_TIMEOUT_SECONDS") or "60")),
            max_tokens=max(64, int(os.getenv("LLM_MAX_TOKENS") or "512")),
            temperature=max(0.0, float(os.getenv("LLM_TEMPERATURE") or "0.0")),
            seed=int(os.getenv("LLM_SEED") or "42"),
            fallback_mode=mode,
        )

    @property
    def chat_completions_endpoint(self) -> str:
        base = self.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        if base.endswith("/v1"):
            return f"{base}/chat/completions"
        return f"{base}/v1/chat/completions"


@dataclass(frozen=True, slots=True)
class RAGConfig:
    """Retrieval and consensus-building parameters for Elasticsearch kNN."""

    top_k_chunks: int = 100
    top_articles: int = 25
    max_chunks_per_article: int = 2
    # Cosine 0.40 corresponds to 70% normalized Elasticsearch similarity ((1 + cos) / 2 = 0.70).
    similarity_threshold: float = 0.40
    prefer_media_diversity: bool = True

    @classmethod
    def from_env(cls) -> RAGConfig:
        return cls(
            top_k_chunks=max(1, int(os.getenv("RAG_TOP_K_CHUNKS") or "100")),
            top_articles=max(1, int(os.getenv("RAG_TOP_ARTICLES") or "25")),
            max_chunks_per_article=max(
                1, int(os.getenv("RAG_MAX_CHUNKS_PER_ARTICLE") or "2")
            ),
            similarity_threshold=float(os.getenv("RAG_SIMILARITY_THRESHOLD") or "0.40"),
            prefer_media_diversity=_parse_bool(
                os.getenv("RAG_PREFER_MEDIA_DIVERSITY"), True
            ),
        )


@dataclass(frozen=True, slots=True)
class FactCheckConfig:
    """Configuration for the Google Fact Check Tools API client."""

    api_key: str | None = None
    base_url: str = DEFAULT_FACT_CHECK_BASE_URL
    language_code: str = "es"
    page_size: int = 10
    timeout_seconds: float = 15.0
    persist_to_postgres: bool = True

    @classmethod
    def from_env(cls) -> FactCheckConfig:
        return cls(
            api_key=(os.getenv("GOOGLE_FACT_CHECK_API_KEY") or "").strip() or None,
            base_url=(
                os.getenv("GOOGLE_FACT_CHECK_BASE_URL") or DEFAULT_FACT_CHECK_BASE_URL
            )
            .strip()
            .rstrip("/"),
            language_code=(os.getenv("GOOGLE_FACT_CHECK_LANGUAGE") or "es").strip(),
            page_size=max(1, min(20, int(os.getenv("GOOGLE_FACT_CHECK_PAGE_SIZE") or "10"))),
            timeout_seconds=max(
                1.0, float(os.getenv("GOOGLE_FACT_CHECK_TIMEOUT_SECONDS") or "15")
            ),
            persist_to_postgres=_parse_bool(
                os.getenv("FACT_CHECK_PERSIST_TO_POSTGRES"), True
            ),
        )


@dataclass(frozen=True, slots=True)
class APISettings:
    """Aggregated configuration for the FastAPI application."""

    title: str = "egIA API"
    version: str = "0.1.0"
    cors_origins: tuple[str, ...] = (
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
    )
    embedding: EmbeddingConfig = field(default_factory=EmbeddingConfig.from_env)
    elastic: ElasticConfig = field(default_factory=ElasticConfig.from_env)
    postgres: PostgresConfig = field(default_factory=PostgresConfig.from_env)
    llm: LLMConfig = field(default_factory=LLMConfig.from_env)
    rag: RAGConfig = field(default_factory=RAGConfig.from_env)
    fact_check: FactCheckConfig = field(default_factory=FactCheckConfig.from_env)

    @classmethod
    def from_env(cls) -> APISettings:
        return cls(
            cors_origins=_parse_csv(
                os.getenv("API_CORS_ORIGINS"),
                (
                    "http://localhost:3000",
                    "http://127.0.0.1:3000",
                    "http://localhost:5173",
                ),
            ),
            embedding=EmbeddingConfig.from_env(),
            elastic=ElasticConfig.from_env(),
            postgres=PostgresConfig.from_env(),
            llm=LLMConfig.from_env(),
            rag=RAGConfig.from_env(),
            fact_check=FactCheckConfig.from_env(),
        )
