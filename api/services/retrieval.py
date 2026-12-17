"""Semantic retrieval over Elasticsearch 9.x with PostgreSQL source enrichment."""

from __future__ import annotations

import logging
import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from api.config import RAGConfig
from api.schemas import SourceArticle, SourceChunk
from api.services.explainability import compute_matched_terms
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
    """Retrieved news articles, query vector, and retrieval trace metadata."""

    query_vector: list[float]
    articles: list[SourceArticle]
    total_hits: int
    similarity_threshold: float = 0.80
    extracted_stems: list[str] = field(default_factory=list)
    hits_above_threshold: int = 0
    hits_after_lexical_guard: int = 0
    filters_applied: dict[str, Any] = field(default_factory=dict)
    es_index: str = "egia-articles-chunks"
    embedding_model: str = "vLLM embeddings"
    embedding_dims: int = 1024


_QUERY_TOKEN_RE = re.compile(r"[a-z0-9áéíóúüñ]{4,}", re.IGNORECASE)
_QUERY_STOPWORDS: frozenset[str] = frozenset(
    {
        "cierto", "verdad", "falso", "falsa", "bulo", "bulos", "mentira", "rumor", "rumores",
        "sobre", "entre", "desde", "hasta", "hacia", "segun", "para", "como", "cuando",
        "donde", "quien", "quienes", "cual", "cuales", "cuanto", "cuanta", "todos", "todas",
        "unos", "unas", "este", "esta", "estos", "estas", "ese", "esa", "esos", "esas",
        "aquel", "aquella", "noticia", "noticias", "medio", "medios", "periodico", "periodicos",
        "dicen", "dice", "pasa", "paso", "pasado", "ocurre", "ocurrido", "sabe", "sabemos",
        "haber", "tener", "hacer", "puede", "pueden", "siendo", "estan", "estaba", "fueron",
        "sera", "seran", "espana", "espanol", "espanola", "espanoles", "madrid", "ano", "anos",
        "mas", "menos", "mayor", "menor", "nuevo", "nueva", "nuevos", "nuevas", "gran",
        "supone", "supondra", "prohibira", "obligatorias", "obligatorio",
    }
)


def _strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _extract_query_stems(question: str) -> list[str]:
    cleaned = _strip_accents(question.lower())
    stems: list[str] = []
    seen: set[str] = set()
    for token in _QUERY_TOKEN_RE.findall(cleaned):
        if token in _QUERY_STOPWORDS:
            continue
        stem = token[:5] if len(token) >= 5 else token
        if stem not in seen:
            seen.add(stem)
            stems.append(stem)
    return stems


def _passes_lexical_guard(
    *,
    question_stems: list[str],
    cosine_score: float,
    title: str,
    chunks: list[dict[str, Any]],
) -> bool:
    """Filter out unrelated borderline kNN hits that share no topic stems with the query."""
    if not question_stems or cosine_score >= 0.56:
        return True
    haystack = _strip_accents(
        f"{title} " + " ".join(c.get("chunk_text", "") for c in chunks)
    ).lower()
    haystack_words = re.findall(r"[a-z0-9]+", haystack)
    matched = 0
    for stem in question_stems:
        if any(w.startswith(stem[:4]) for w in haystack_words):
            matched += 1
    if cosine_score < 0.48 and len(question_stems) >= 2:
        return matched >= 2
    return matched >= 1


def _clean_snippet_markdown(text: str) -> str:
    """Strip common Markdown syntax from ES news chunks for clean plain-text snippets."""
    cleaned = text.strip()
    if not cleaned:
        return ""
    cleaned = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"(?m)^#{1,6}\s+", "", cleaned)
    cleaned = re.sub(r"(?m)^>\s?", "", cleaned)
    cleaned = re.sub(r"(?m)^[-*+]\s+", "", cleaned)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"__([^_]+)__", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\w)\*([^*\n]+)\*(?!\w)", r"\1", cleaned)
    cleaned = re.sub(r"`([^`\n]+)`", r"\1", cleaned)
    cleaned = cleaned.replace("**", "")
    return re.sub(r"\s+", " ", cleaned).strip()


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
    """Select top-k articles using round-robin outlet diversification when enabled."""
    if len(ranked_groups) <= limit or not prefer_media_diversity:
        return ranked_groups[:limit]

    buckets: dict[str, list[tuple[str, float, list[dict[str, Any]]]]] = defaultdict(list)
    outlet_order: list[str] = []
    for entry in ranked_groups:
        media_slug = str(entry[2][0]["_source"].get("media") or "unknown").strip().lower() or "unknown"
        if media_slug not in buckets:
            outlet_order.append(media_slug)
        buckets[media_slug].append(entry)

    selected: list[tuple[str, float, list[dict[str, Any]]]] = []
    idx_by_outlet: dict[str, int] = {m: 0 for m in outlet_order}

    while len(selected) < limit:
        progressed = False
        for media_slug in outlet_order:
            pos = idx_by_outlet[media_slug]
            items = buckets[media_slug]
            if pos < len(items):
                selected.append(items[pos])
                idx_by_outlet[media_slug] = pos + 1
                progressed = True
                if len(selected) >= limit:
                    break
        if not progressed:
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

        filters_applied: dict[str, Any] = {}
        if media:
            filters_applied["media"] = [m.strip().lower() for m in media if m and m.strip()]
        if topic and topic.strip():
            filters_applied["topic"] = topic.strip().lower()
        if date_from:
            filters_applied["date_from"] = date_from.isoformat()
        if date_to:
            filters_applied["date_to"] = date_to.isoformat()

        emb_cfg = getattr(self.embedding_client, "config", None)
        emb_model = str(getattr(emb_cfg, "model", None) or "vLLM embeddings")
        emb_dims = int(getattr(emb_cfg, "dims", None) or len(query_vector) or 1024)
        question_stems = _extract_query_stems(question)

        if not self.es_client.indices.exists(index=self.es_config.index_name):
            return RetrievalResult(
                query_vector=query_vector,
                articles=[],
                total_hits=0,
                similarity_threshold=threshold,
                extracted_stems=question_stems,
                hits_above_threshold=0,
                hits_after_lexical_guard=0,
                filters_applied=filters_applied,
                es_index=self.es_config.index_name,
                embedding_model=emb_model,
                embedding_dims=emb_dims,
            )

        response = self.es_client.search(
            index=self.es_config.index_name,
            size=top_k_chunks,
            knn=knn_body,
            _source={"excludes": ["embedding"]},
        )
        hits = list(response.get("hits", {}).get("hits", []))

        chunks_by_article: dict[str, list[dict[str, Any]]] = defaultdict(list)
        seen_chunk_ids: set[str] = set()
        hits_above_threshold = 0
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
            hits_above_threshold += 1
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
            return RetrievalResult(
                query_vector=query_vector,
                articles=[],
                total_hits=len(hits),
                similarity_threshold=threshold,
                extracted_stems=question_stems,
                hits_above_threshold=hits_above_threshold,
                hits_after_lexical_guard=0,
                filters_applied=filters_applied,
                es_index=self.es_config.index_name,
                embedding_model=emb_model,
                embedding_dims=emb_dims,
            )

        ranked_groups: list[tuple[str, float, list[dict[str, Any]]]] = []
        for article_id, article_chunks in chunks_by_article.items():
            ordered_chunks = sorted(
                article_chunks,
                key=lambda item: (-item["score"], item["chunk_index"], item["chunk_id"]),
            )[: self.rag_config.max_chunks_per_article]
            max_score = ordered_chunks[0]["score"]
            title_text = str(ordered_chunks[0]["_source"].get("title") or "")
            if not _passes_lexical_guard(
                question_stems=question_stems,
                cosine_score=max_score,
                title=title_text,
                chunks=ordered_chunks,
            ):
                continue
            ranked_groups.append((article_id, max_score, ordered_chunks))

        hits_after_lexical = len(ranked_groups)
        if not ranked_groups:
            return RetrievalResult(
                query_vector=query_vector,
                articles=[],
                total_hits=len(hits),
                similarity_threshold=threshold,
                extracted_stems=question_stems,
                hits_above_threshold=hits_above_threshold,
                hits_after_lexical_guard=0,
                filters_applied=filters_applied,
                es_index=self.es_config.index_name,
                embedding_model=emb_model,
                embedding_dims=emb_dims,
            )

        ranked_groups.sort(key=lambda item: (-item[1], item[0]))
        best_score = ranked_groups[0][1]
        if best_score >= 0.55:
            min_relative = max(threshold, best_score - 0.16)
            ranked_groups = [g for g in ranked_groups if g[1] >= min_relative]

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
            resolved_title = str(meta.get("title") or lead_src.get("title") or "").strip()
            matched_terms = compute_matched_terms(
                question,
                resolved_title,
                [c.chunk_text for c in source_chunks],
            )
            sources.append(
                SourceArticle(
                    citation_id=f"P{idx}",
                    article_id=article_id,
                    media=media_slug,
                    media_display_name=media_display,
                    authors=authors,
                    title=resolved_title,
                    url=str(meta.get("url") or lead_src.get("url") or "").strip(),
                    published_at=published_at,
                    topic=str(meta.get("topic") or lead_src.get("topic") or "").strip(),
                    section=meta.get("section") or lead_src.get("section"),
                    score=max_score,
                    matched_terms=matched_terms,
                    snippet=_clean_snippet_markdown(source_chunks[0].chunk_text),
                    chunks=source_chunks,
                )
            )

        return RetrievalResult(
            query_vector=query_vector,
            articles=sources,
            total_hits=len(hits),
            similarity_threshold=threshold,
            extracted_stems=question_stems,
            hits_above_threshold=hits_above_threshold,
            hits_after_lexical_guard=hits_after_lexical,
            filters_applied=filters_applied,
            es_index=self.es_config.index_name,
            embedding_model=emb_model,
            embedding_dims=emb_dims,
        )
