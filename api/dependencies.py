"""Dependency wiring and application container for FastAPI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Request

from api.config import APISettings
from api.services.fact_check import FactCheckService, GoogleFactCheckClient
from api.services.pipeline import QueryPipelineService
from api.services.retrieval import SemanticRetriever
from api.services.synthesis import LLMChatClient, NewsConsensusSynthesizer
from rag.embeddings import VLLMEmbeddingClient
from storage.elastic.sync import build_es_client


@dataclass
class AppContainer:
    """Shared service instances attached to ``app.state.container``."""

    settings: APISettings
    embedding_client: VLLMEmbeddingClient
    es_client: Any
    pipeline_service: QueryPipelineService

    @classmethod
    def from_settings(cls, settings: APISettings | None = None) -> AppContainer:
        cfg = settings or APISettings.from_env()
        embedding_client = VLLMEmbeddingClient(cfg.embedding)
        es_client = build_es_client(cfg.elastic)
        retriever = SemanticRetriever(
            embedding_client=embedding_client,
            es_client=es_client,
            es_config=cfg.elastic,
            rag_config=cfg.rag,
            pg_config=cfg.postgres,
        )
        chat_client = LLMChatClient(cfg.llm)
        synthesizer = NewsConsensusSynthesizer(
            config=cfg.llm,
            chat_client=chat_client,
        )
        fact_checker = FactCheckService(
            config=cfg.fact_check,
            client=GoogleFactCheckClient(cfg.fact_check),
            embedding_client=embedding_client,
            chat_client=chat_client,
            pg_config=cfg.postgres,
        )
        pipeline_service = QueryPipelineService(
            retriever=retriever,
            synthesizer=synthesizer,
            fact_checker=fact_checker,
        )
        return cls(
            settings=cfg,
            embedding_client=embedding_client,
            es_client=es_client,
            pipeline_service=pipeline_service,
        )

    def close(self) -> None:
        if hasattr(self.es_client, "close"):
            try:
                self.es_client.close()
            except Exception:
                pass
        if hasattr(self.embedding_client, "session"):
            try:
                self.embedding_client.session.close()
            except Exception:
                pass


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


def get_pipeline_service(request: Request) -> QueryPipelineService:
    return get_container(request).pipeline_service


def get_settings(request: Request) -> APISettings:
    return get_container(request).settings
