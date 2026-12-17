"""Versioned Pydantic schemas for egIA Kafka event payloads."""

from __future__ import annotations

import hashlib
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

SCHEMA_VERSION = "1.0"


def compute_url_hash(url: str | None, fallback: str = "") -> str:
    """Compute a deterministic SHA-256 hash key for an article URL or fallback identifier."""
    candidate = (url or "").strip() or fallback.strip()
    if not candidate:
        return ""
    return hashlib.sha256(candidate.encode("utf-8")).hexdigest()[:32]


class RawArticleEvent(BaseModel):
    """Payload emitted to ``raw.articles`` after scraping a Markdown article."""

    schema_version: str = Field(default=SCHEMA_VERSION)
    event_type: Literal["raw_article_scraped"] = "raw_article_scraped"
    emitted_at: str = Field(..., min_length=1)
    article_id: str = ""
    url_hash: str = ""
    media: str = ""
    topic: str = ""
    section: str | None = None
    title: str = ""
    url: str = ""
    published_at: Any = None
    raw_path: str = Field(..., min_length=1)
    relative_path: str = ""

    @field_validator("schema_version")
    @classmethod
    def _check_major_version(cls, value: str) -> str:
        major = value.split(".", 1)[0]
        if major != "1":
            raise ValueError(f"Unsupported schema_version: {value!r}")
        return value

    @model_validator(mode="after")
    def _populate_url_hash(self) -> RawArticleEvent:
        if not self.url_hash:
            self.url_hash = compute_url_hash(
                self.url,
                fallback=self.article_id or self.relative_path or self.raw_path,
            )
        return self


class CleanedArticleEvent(BaseModel):
    """Payload emitted to ``cleaned.articles`` once Markdown cleaning succeeds."""

    schema_version: str = Field(default=SCHEMA_VERSION)
    event_type: Literal["article_cleaned"] = "article_cleaned"
    cleaned_at: str = Field(..., min_length=1)
    article_id: str = ""
    url_hash: str = ""
    media: str = Field(..., min_length=1)
    topic: str = ""
    title: str = ""
    url: str = ""
    published_at: Any = None
    word_count: int = Field(..., ge=0)
    relative_path: str = Field(..., min_length=1)
    cleaned_path: str = Field(..., min_length=1)

    @field_validator("schema_version")
    @classmethod
    def _check_major_version(cls, value: str) -> str:
        major = value.split(".", 1)[0]
        if major != "1":
            raise ValueError(f"Unsupported schema_version: {value!r}")
        return value

    @model_validator(mode="after")
    def _populate_url_hash(self) -> CleanedArticleEvent:
        if not self.url_hash:
            self.url_hash = compute_url_hash(
                self.url,
                fallback=self.article_id or self.relative_path or self.cleaned_path,
            )
        return self


class DeadLetterEvent(BaseModel):
    """Payload emitted to ``dlq.articles`` for permanently failed or malformed messages."""

    schema_version: str = Field(default=SCHEMA_VERSION)
    event_type: Literal["dead_letter"] = "dead_letter"
    failed_at: str = Field(..., min_length=1)
    source_topic: str = Field(..., min_length=1)
    source_partition: int
    source_offset: int
    error_type: str = Field(..., min_length=1)
    error_message: str = Field(..., min_length=1)
    attempts: int = Field(..., ge=1)
    raw_payload: str = ""
