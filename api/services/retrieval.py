"""Semantic retrieval over Elasticsearch 9.x with PostgreSQL source enrichment."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from api.config import RAGConfig
from api.schemas import SourceArticle, SourceChunk
from rag.embeddings import VLLMEmbeddingClient
from storage.elastic.sync import ElasticConfig
from storage.postgres.db import PostgresConfig, get_connection
from storage.postgres.queries import get_articles_metadata_by_ids

logger = logging.getLogger("egia.api.retrieval")

DEFAULT_MEDIA_DISPLAY_NAMES: dict[str, str] = {
    "20minutos": "20minutos",
    "antena3": "Antena 3 Noticias",
    "diario_publico": "Público",
    "eitb": "EITB / Orain",
    "elcorreo": "El Correo",
    "eldiario": "elDiario.es",
    "elmundo": "El Mundo",
    "elpais": "El País",
    "g24": "G24 (TVG)",
    "lacuatro": "Noticias Cuatro",
    "larazon": "La Razón",
    "okdiario": "OKDIARIO",
    "rtve": "RTVE Noticias",
    "telecinco": "Informativos Telecinco",
}


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    """Retrieved news articles and query vector."""

    query_vector: list[float]
    articles: list[SourceArticle]
    total_hits: int


def _es_cosine_score(raw_score: Any) -> float:
    """Convert Elasticsearch ``dense_vector`` cosine score ``(1 + cos) / 2`` to ``[-1, 1]``."""
    val = float(raw_score or 0.0)
    cosine = 2.0 * val - 1.0
    return max(-1.0, min(1.0, round(cosine, 6)))


def _build_knn_filters(
    *,
    media: list[str] | None = None,
    topic: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[dict[str, Any]]:
    filters: list[dict[str, Any]] = []
    if media:
        cleaned = [m.strip().lower() for m in media if m and m.strip()]
        if cleaned:
            filters.append({"terms": {"media": cleaned}})
    if topic and topic.strip():
        filters.append({"term": {"topic": topic.strip().lower()}})
    if date_from or date_to:
        date_range: dict[str, str] = {}
        if date_from:
            date_range["gte"] = f"{date_from.isoformat()}T00:00:00Z"
        if date_to:
            date_range["lte"] = f"{date_to.isoformat()}T23:59:59Z"
        filters.append({"range": {"published_at": date_range}})
    return filters


def _select_diverse_articles(
    ranked_groups: list[tuple[str, float, list[dict[str, Any]]]],
    *,
    limit: int,
    prefer_media_diversity: bool,
) -> list[tuple[str, float, list[dict[str, Any]]]]:
    if len(ranked_groups) <= limit or not prefer_media_diversity:
        return ranked_groups[:limit]

    selected: list[tuple[str, float, list[dict[str, Any]]]] = []
    seen_articles: set[str] = set()
    seen_media: set[str] = set()

    for entry in ranked_groups:
        article_id, _, chunks = entry
        media_slug = str(chunks[0]["_source"].get("media") or "").strip().lower()
        if media_slug and media_slug not in seen_media:
            selected.append(entry)
            seen_articles.add(article_id)
            seen_media.add(media_slug)
            if len(selected) >= limit:
                return selected

    for entry in ranked_groups:
        article_id = entry[0]
        if article_id not in seen_articles:
            selected.append(entry)
            seen_articles.add(article_id)
            if len(selected) >= limit:
                break

    return selected


class SemanticRetriever:
    """Embeds user questions, runs kNN search in Elasticsearch, and enriches from PostgreSQL."""

    def __init__(
        self,
        *,
        embedding_client: VLLMEmbeddingClient,
        es_client: Any,
        es_config: ElasticConfig,
        rag_config: RAGConfig,
        pg_config: PostgresConfig | None = None,
        pg_connection_factory: Callable[[PostgresConfig], Any] = get_connection,
    ) -> None:
        self.embedding_client = embedding_client
        self.es_client = es_client
        self.es_config = es_config
        self.rag_config = rag_config
        self.pg_config = pg_config
        self.pg_connection_factory = pg_connection_factory

    def _fetch_postgres_metadata(self, article_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not article_ids or self.pg_config is None:
            return {}
        try:
            self.pg_config.connect_kwargs()
        except ValueError:
            return {}

        try:
            with self.pg_connection_factory(self.pg_config) as conn:
                return get_articles_metadata_by_ids(conn, article_ids)
        except Exception as exc:
            logger.warning("Skipping PostgreSQL metadata enrichment: %s", exc)
            return {}

    def retrieve(
        self,
        question: str,
        *,
        media: list[str] | None = None,
        topic: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        top_articles: int | None = None,
        similarity_threshold: float | None = None,
    ) -> RetrievalResult:
        """Convert ``question`` to an embedding, query Elasticsearch, and enrich sources."""
        vectors = self.embedding_client.embed_texts([question], role="query")
        if not vectors:
            raise RuntimeError("Embedding client returned no vector for query")
        query_vector = vectors[0]

        target_articles = top_articles or self.rag_config.top_articles
        threshold = (
            self.rag_config.similarity_threshold
            if similarity_threshold is None
            else similarity_threshold
        )
        top_k_chunks = max(
            self.rag_config.top_k_chunks,
            target_articles * self.rag_config.max_chunks_per_article * 2,
        )

        knn_body: dict[str, Any] = {
            "field": "embedding",
            "query_vector": query_vector,
            "k": top_k_chunks,
            "num_candidates": max(top_k_chunks * 4, 100),
        }
        filters = _build_knn_filters(
            media=media,
            topic=topic,
            date_from=date_from,
            date_to=date_to,
        )
        if filters:
            knn_body["filter"] = filters[0] if len(filters) == 1 else {"bool": {"filter": filters}}

        if not self.es_client.indices.exists(index=self.es_config.index_name):
            return RetrievalResult(query_vector=query_vector, articles=[], total_hits=0)

        response = self.es_client.search(
            index=self.es_config.index_name,
            size=top_k_chunks,
            knn=knn_body,
            _source={"excludes": ["embedding"]},
        )
        hits = list(response.get("hits", {}).get("hits", []))

        chunks_by_article: dict[str, list[dict[str, Any]]] = defaultdict(list)
        seen_chunk_ids: set[str] = set()
        for hit in hits:
            src = hit.get("_source") or {}
            article_id = str(src.get("article_id") or "").strip()
            chunk_id = str(src.get("chunk_id") or hit.get("_id") or "").strip()
            if not article_id or not chunk_id or chunk_id in seen_chunk_ids:
                continue
            seen_chunk_ids.add(chunk_id)
            cosine_score = _es_cosine_score(hit.get("_score"))
            if cosine_score < threshold:
                continue
            chunks_by_article[article_id].append(
                {
                    "_source": src,
                    "chunk_id": chunk_id,
                    "chunk_index": int(src.get("chunk_index", 0)),
                    "chunk_text": str(src.get("chunk_text") or "").strip(),
                    "score": cosine_score,
                }
            )

        if not chunks_by_article:
            return RetrievalResult(query_vector=query_vector, articles=[], total_hits=len(hits))

        ranked_groups: list[tuple[str, float, list[dict[str, Any]]]] = []
        for article_id, article_chunks in chunks_by_article.items():
            ordered_chunks = sorted(
                article_chunks,
                key=lambda item: (-item["score"], item["chunk_index"], item["chunk_id"]),
            )[: self.rag_config.max_chunks_per_article]
            max_score = ordered_chunks[0]["score"]
            ranked_groups.append((article_id, max_score, ordered_chunks))

        ranked_groups.sort(key=lambda item: (-item[1], item[0]))
        chosen_groups = _select_diverse_articles(
            ranked_groups,
            limit=target_articles,
            prefer_media_diversity=self.rag_config.prefer_media_diversity,
        )

        pg_meta = self._fetch_postgres_metadata([aid for aid, _, _ in chosen_groups])

        sources: list[SourceArticle] = []
        for idx, (article_id, max_score, ordered_chunks) in enumerate(chosen_groups, start=1):
            lead_src = ordered_chunks[0]["_source"]
            meta = pg_meta.get(article_id, {})
            media_slug = str(meta.get("media") or lead_src.get("media") or "").strip().lower()
            media_display = str(
                meta.get("media_display_name")
                or DEFAULT_MEDIA_DISPLAY_NAMES.get(media_slug)
                or media_slug
            )
            published_raw = meta.get("published_at_utc") or lead_src.get("published_at")
            published_at = (
                published_raw.isoformat()
                if hasattr(published_raw, "isoformat")
                else (str(published_raw) if published_raw else None)
            )
            authors = [str(a) for a in (meta.get("authors") or []) if str(a).strip()]
            source_chunks = [
                SourceChunk(
                    chunk_id=chunk["chunk_id"],
                    chunk_index=chunk["chunk_index"],
                    chunk_text=chunk["chunk_text"],
                    score=chunk["score"],
                )
                for chunk in ordered_chunks
            ]
            sources.append(
                SourceArticle(
                    citation_id=f"P{idx}",
                    article_id=article_id,
                    media=media_slug,
                    media_display_name=media_display,
                    authors=authors,
                    title=str(meta.get("title") or lead_src.get("title") or "").strip(),
                    url=str(meta.get("url") or lead_src.get("url") or "").strip(),
                    published_at=published_at,
                    topic=str(meta.get("topic") or lead_src.get("topic") or "").strip(),
                    section=meta.get("section") or lead_src.get("section"),
                    score=max_score,
                    snippet=source_chunks[0].chunk_text,
                    chunks=source_chunks,
                )
            )

        return RetrievalResult(
            query_vector=query_vector,
            articles=sources,
            total_hits=len(hits),
        )
