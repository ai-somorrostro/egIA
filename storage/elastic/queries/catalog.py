"""Catalog of analytical and full-text Elasticsearch queries for egIA.

Every query targets only fields declared in
``storage/elastic/mappings/articles_chunks.mapping.json`` and returns standard
Elasticsearch JSON DSL compatible with both ``elasticsearch-py`` and Kibana Dev Tools.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

DEFAULT_SOURCE_EXCLUDES: tuple[str, ...] = ("embedding",)


@dataclass(frozen=True, slots=True)
class QueryDefinition:
    """Metadata, DSL builder, and result interpreter for one project query."""

    query_id: str
    question: str
    description: str
    techniques: tuple[str, ...]
    optimization_notes: str
    builder: Callable[..., dict[str, Any]]
    interpreter: Callable[[dict[str, Any]], dict[str, Any]]

    def build(self, **kwargs: Any) -> dict[str, Any]:
        """Build the Elasticsearch ``_search`` request body."""
        return self.builder(**kwargs)

    def interpret(self, response: dict[str, Any]) -> dict[str, Any]:
        """Extract key metrics, top evidence, and human-readable interpretation."""
        return self.interpreter(response)


def _source_without_embeddings(
    includes: Sequence[str] | None = None,
) -> dict[str, Any]:
    spec: dict[str, Any] = {"excludes": list(DEFAULT_SOURCE_EXCLUDES)}
    if includes:
        spec["includes"] = list(includes)
    return spec


def _extract_total_hits(response: dict[str, Any]) -> int:
    total = response.get("hits", {}).get("total", 0)
    if isinstance(total, dict):
        return int(total.get("value", 0))
    return int(total or 0)


def _summarize_hit(hit: dict[str, Any]) -> dict[str, Any]:
    src = hit.get("_source") or {}
    item: dict[str, Any] = {
        "article_id": src.get("article_id"),
        "chunk_id": src.get("chunk_id") or hit.get("_id"),
        "media": src.get("media"),
        "topic": src.get("topic"),
        "title": src.get("title"),
        "published_at": src.get("published_at"),
        "url": src.get("url"),
        "score": hit.get("_score"),
    }
    if hit.get("sort") is not None:
        item["sort"] = hit["sort"]
    if hit.get("highlight"):
        item["highlight"] = hit["highlight"]
    return item


def _interpret_hits_base(
    response: dict[str, Any],
    *,
    label: str,
    max_samples: int = 5,
) -> dict[str, Any]:
    took_ms = int(response.get("took", 0))
    total_hits = _extract_total_hits(response)
    raw_hits = list(response.get("hits", {}).get("hits", []))
    samples = [_summarize_hit(hit) for hit in raw_hits[:max_samples]]
    media_seen = sorted({str(h["media"]) for h in samples if h.get("media")})

    if total_hits == 0:
        summary = f"{label}: 0 fragmentos coincidentes ({took_ms} ms)."
    else:
        media_note = f" (medios en muestra: {', '.join(media_seen)})" if media_seen else ""
        summary = (
            f"{label}: {total_hits} fragmentos coincidentes en {took_ms} ms; "
            f"se muestran los {len(samples)} principales{media_note}."
        )
    return {
        "took_ms": took_ms,
        "total_hits": total_hits,
        "returned_hits": len(raw_hits),
        "samples": samples,
        "summary": summary,
    }


# ---------------------------------------------------------------------------
# Q1: Bool completa (must + filter + should + must_not)
# ---------------------------------------------------------------------------


def build_q1_bool_completa(
    *,
    must_text: str = "vivienda",
    should_title_terms: str = "alquiler desalojo",
    media: Sequence[str] = ("elpais", "eldiario", "rtve", "20minutos"),
    published_since: str = "now-30d/d",
    excluded_topic: str = "opinion",
    size: int = 10,
) -> dict[str, Any]:
    """Build a full ``bool`` query separating scoring clauses from cached filters."""
    return {
        "size": size,
        "track_total_hits": True,
        "_source": _source_without_embeddings(
            ["article_id", "chunk_id", "media", "topic", "title", "url", "published_at", "chunk_text"]
        ),
        "query": {
            "bool": {
                "must": [
                    {
                        "match": {
                            "chunk_text": {
                                "query": must_text,
                                "operator": "and",
                            }
                        }
                    }
                ],
                "should": [
                    {
                        "match": {
                            "title": {
                                "query": should_title_terms,
                                "boost": 2.0,
                            }
                        }
                    }
                ],
                "filter": [
                    {"terms": {"media": [m.strip().lower() for m in media]}},
                    {"range": {"published_at": {"gte": published_since}}},
                ],
                "must_not": [
                    {"term": {"topic": excluded_topic.strip().lower()}},
                ],
            }
        },
        "sort": [
            {"_score": {"order": "desc"}},
            {"published_at": {"order": "desc", "missing": "_last"}},
        ],
    }


def interpret_q1_bool_completa(response: dict[str, Any]) -> dict[str, Any]:
    return _interpret_hits_base(
        response,
        label="Búsqueda bool filtrada sin opinión",
    )


# ---------------------------------------------------------------------------
# Q2: Fuzziness + Highlight
# ---------------------------------------------------------------------------


def build_q2_fuzzy_highlight(
    *,
    query_text: str = "inflaccion",
    size: int = 8,
) -> dict[str, Any]:
    """Build a typo-tolerant ``multi_match`` query with highlighted snippets."""
    return {
        "size": size,
        "track_total_hits": True,
        "_source": _source_without_embeddings(
            ["article_id", "chunk_id", "media", "topic", "title", "url", "published_at"]
        ),
        "query": {
            "bool": {
                "must": [
                    {
                        "multi_match": {
                            "query": query_text,
                            "fields": ["title^2", "chunk_text"],
                            "fuzziness": "AUTO",
                            "prefix_length": 1,
                            "max_expansions": 50,
                        }
                    }
                ]
            }
        },
        "highlight": {
            "pre_tags": ["**"],
            "post_tags": ["**"],
            "fields": {
                "title": {"number_of_fragments": 1},
                "chunk_text": {"fragment_size": 180, "number_of_fragments": 2},
            },
        },
    }


def interpret_q2_fuzzy_highlight(response: dict[str, Any]) -> dict[str, Any]:
    base = _interpret_hits_base(response, label="Búsqueda difusa con resaltado")
    highlighted_count = sum(1 for item in base["samples"] if item.get("highlight"))
    if base["total_hits"] > 0:
        base["summary"] += f" {highlighted_count} muestras incluyen fragmentos resaltados."
    return base


# ---------------------------------------------------------------------------
# Q3: Match phrase + Slop
# ---------------------------------------------------------------------------


def build_q3_phrase_slop(
    *,
    phrase: str = "salario minimo interprofesional",
    slop: int = 3,
    size: int = 10,
) -> dict[str, Any]:
    """Build a proximity phrase query allowing up to ``slop`` intervening/reordered tokens."""
    return {
        "size": size,
        "track_total_hits": True,
        "_source": _source_without_embeddings(
            ["article_id", "chunk_id", "media", "topic", "title", "url", "published_at"]
        ),
        "query": {
            "match_phrase": {
                "chunk_text": {
                    "query": phrase,
                    "slop": slop,
                }
            }
        },
        "highlight": {
            "pre_tags": ["**"],
            "post_tags": ["**"],
            "fields": {
                "chunk_text": {"fragment_size": 180, "number_of_fragments": 2},
            },
        },
    }


def interpret_q3_phrase_slop(response: dict[str, Any]) -> dict[str, Any]:
    return _interpret_hits_base(
        response,
        label="Frase con proximidad (match_phrase + slop)",
    )


# ---------------------------------------------------------------------------
# Q4: Agregación anidada por medio -> temática + métricas
# ---------------------------------------------------------------------------


def build_q4_aggs_media_topic(
    *,
    max_media: int = 20,
    max_topics: int = 10,
) -> dict[str, Any]:
    """Build nested ``terms`` aggregations by media and topic with cardinality and word stats."""
    return {
        "size": 0,
        "track_total_hits": True,
        "aggs": {
            "by_media": {
                "terms": {
                    "field": "media",
                    "size": max_media,
                    "order": {"unique_articles": "desc"},
                },
                "aggs": {
                    "unique_articles": {"cardinality": {"field": "article_id"}},
                    "avg_word_count": {"avg": {"field": "word_count"}},
                    "by_topic": {
                        "terms": {"field": "topic", "size": max_topics},
                        "aggs": {
                            "unique_articles": {"cardinality": {"field": "article_id"}},
                            "word_stats": {"stats": {"field": "word_count"}},
                        },
                    },
                },
            }
        },
    }


def interpret_q4_aggs_media_topic(response: dict[str, Any]) -> dict[str, Any]:
    took_ms = int(response.get("took", 0))
    total_hits = _extract_total_hits(response)
    media_buckets = (
        response.get("aggregations", {}).get("by_media", {}).get("buckets", [])
    )

    parsed_media: list[dict[str, Any]] = []
    for mb in media_buckets:
        topics = [
            {
                "topic": str(tb.get("key")),
                "chunks": int(tb.get("doc_count", 0)),
                "unique_articles": int(tb.get("unique_articles", {}).get("value", 0)),
                "avg_words": round(
                    float(tb.get("word_stats", {}).get("avg") or 0.0), 1
                ),
            }
            for tb in mb.get("by_topic", {}).get("buckets", [])
        ]
        parsed_media.append(
            {
                "media": str(mb.get("key")),
                "chunks": int(mb.get("doc_count", 0)),
                "unique_articles": int(mb.get("unique_articles", {}).get("value", 0)),
                "avg_word_count": round(
                    float(mb.get("avg_word_count", {}).get("value") or 0.0), 1
                ),
                "top_topics": topics[:3],
            }
        )

    if not parsed_media:
        summary = f"Agregación medio->temática: sin buckets ({total_hits} chunks, {took_ms} ms)."
    else:
        leader = parsed_media[0]
        summary = (
            f"Agregación medio->temática sobre {total_hits} chunks en {took_ms} ms: "
            f"{len(parsed_media)} medios activos; lidera '{leader['media']}' con "
            f"{leader['unique_articles']} artículos únicos ({leader['chunks']} fragmentos, "
            f"media {leader['avg_word_count']} palabras/fragmento)."
        )
    return {
        "took_ms": took_ms,
        "total_hits": total_hits,
        "buckets": parsed_media,
        "summary": summary,
    }


# ---------------------------------------------------------------------------
# Q5: Date histogram diario -> sub-agregación por medio
# ---------------------------------------------------------------------------


def build_q5_aggs_daily_media(
    *,
    published_since: str = "now-14d/d",
    max_media_per_day: int = 15,
) -> dict[str, Any]:
    """Build a daily ``date_histogram`` with per-media nested ``terms`` and cardinality."""
    return {
        "size": 0,
        "track_total_hits": True,
        "query": {
            "bool": {
                "filter": [
                    {"range": {"published_at": {"gte": published_since}}},
                ]
            }
        },
        "aggs": {
            "daily": {
                "date_histogram": {
                    "field": "published_at",
                    "calendar_interval": "day",
                    "min_doc_count": 1,
                    "order": {"_key": "desc"},
                },
                "aggs": {
                    "unique_articles": {"cardinality": {"field": "article_id"}},
                    "by_media": {
                        "terms": {"field": "media", "size": max_media_per_day},
                        "aggs": {
                            "unique_articles": {"cardinality": {"field": "article_id"}},
                        },
                    },
                },
            }
        },
    }


def interpret_q5_aggs_daily_media(response: dict[str, Any]) -> dict[str, Any]:
    took_ms = int(response.get("took", 0))
    total_hits = _extract_total_hits(response)
    day_buckets = (
        response.get("aggregations", {}).get("daily", {}).get("buckets", [])
    )

    parsed_days: list[dict[str, Any]] = []
    for db in day_buckets:
        day_label = str(db.get("key_as_string") or db.get("key"))[:10]
        top_media = [
            {
                "media": str(mb.get("key")),
                "chunks": int(mb.get("doc_count", 0)),
                "unique_articles": int(mb.get("unique_articles", {}).get("value", 0)),
            }
            for mb in db.get("by_media", {}).get("buckets", [])[:5]
        ]
        parsed_days.append(
            {
                "date": day_label,
                "chunks": int(db.get("doc_count", 0)),
                "unique_articles": int(db.get("unique_articles", {}).get("value", 0)),
                "top_media": top_media,
            }
        )

    if not parsed_days:
        summary = f"Serie diaria por medio: sin publicaciones en el rango ({took_ms} ms)."
    else:
        latest = parsed_days[0]
        summary = (
            f"Serie diaria sobre {total_hits} chunks en {took_ms} ms: {len(parsed_days)} días con "
            f"actividad; día más reciente ({latest['date']}): {latest['unique_articles']} "
            f"artículos únicos ({latest['chunks']} fragmentos)."
        )
    return {
        "took_ms": took_ms,
        "total_hits": total_hits,
        "buckets": parsed_days,
        "summary": summary,
    }


# ---------------------------------------------------------------------------
# Q6: Búsqueda multi-campo optimizada (_source + orden determinista + paginación)
# ---------------------------------------------------------------------------


def build_q6_text_paginated_optimized(
    *,
    query_text: str = "inteligencia artificial",
    page: int = 1,
    page_size: int = 5,
    search_after: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Build a paginated ``multi_match`` query excluding the 1024d ``embedding`` vector."""
    safe_page = max(1, int(page))
    safe_size = max(1, min(100, int(page_size)))
    body: dict[str, Any] = {
        "size": safe_size,
        "track_total_hits": True,
        "_source": _source_without_embeddings(
            ["article_id", "chunk_id", "chunk_index", "media", "topic", "title", "url", "published_at", "word_count"]
        ),
        "query": {
            "bool": {
                "must": [
                    {
                        "multi_match": {
                            "query": query_text,
                            "fields": ["title^2", "chunk_text"],
                            "type": "best_fields",
                        }
                    }
                ]
            }
        },
        "sort": [
            {"published_at": {"order": "desc", "missing": "_last"}},
            {"chunk_id": {"order": "asc"}},
        ],
    }
    if search_after is not None:
        # Elasticsearch forbids combining non-zero `from` with `search_after`.
        body["search_after"] = list(search_after)
    else:
        body["from"] = (safe_page - 1) * safe_size
    return body


def interpret_q6_text_paginated_optimized(response: dict[str, Any]) -> dict[str, Any]:
    base = _interpret_hits_base(response, label="Búsqueda paginada sin vector")
    samples = base["samples"]
    next_cursor = samples[-1].get("sort") if samples else None
    base["next_search_after"] = next_cursor
    if next_cursor is not None:
        base["summary"] += f" Cursor search_after para página siguiente: {next_cursor}."
    return base


# ---------------------------------------------------------------------------
# Catálogo público
# ---------------------------------------------------------------------------

QUERY_CATALOG: dict[str, QueryDefinition] = {
    "Q1_bool_completa": QueryDefinition(
        query_id="Q1_bool_completa",
        question=(
            "¿Qué noticias recientes de El País, elDiario.es, RTVE o 20minutos tratan "
            "sobre vivienda (priorizando alquiler o desalojo en el titular), excluyendo opinión?"
        ),
        description=(
            "Consulta booleana completa combinando must, should, filter y must_not."
        ),
        techniques=("bool.must", "bool.should", "bool.filter", "bool.must_not", "boost", "_source"),
        optimization_notes=(
            "Usa filter para media y rango de fechas (sin calcular _score y aprovechando "
            "la caché de bitsets de ES) y excluye embedding en _source."
        ),
        builder=build_q1_bool_completa,
        interpreter=interpret_q1_bool_completa,
    ),
    "Q2_fuzzy_highlight": QueryDefinition(
        query_id="Q2_fuzzy_highlight",
        question=(
            "¿Qué noticias coinciden con términos escritos con erratas (p. ej. 'inflaccion') "
            "mostrando los fragmentos exactos resaltados?"
        ),
        description=(
            "Búsqueda multi-campo tolerante a errores tipográficos con resaltado contextual."
        ),
        techniques=("multi_match", "fuzziness:AUTO", "prefix_length", "highlight", "_source"),
        optimization_notes=(
            "Fija prefix_length=1 y max_expansions=50 para acotar el coste de autómata "
            "difuso y excluye embedding en _source."
        ),
        builder=build_q2_fuzzy_highlight,
        interpreter=interpret_q2_fuzzy_highlight,
    ),
    "Q3_phrase_slop": QueryDefinition(
        query_id="Q3_phrase_slop",
        question=(
            "¿Qué medios publican menciones próximas a 'salario mínimo interprofesional' "
            "aunque existan palabras intercaladas?"
        ),
        description=(
            "Búsqueda de frase con distancia de términos (slop=3) y resaltado."
        ),
        techniques=("match_phrase", "slop", "highlight", "_source"),
        optimization_notes=(
            "Acota slop=3 sobre chunk_text analizado con spanish para equilibrar recall "
            "y latencia sin recorrer el campo vector."
        ),
        builder=build_q3_phrase_slop,
        interpreter=interpret_q3_phrase_slop,
    ),
    "Q4_aggs_media_topic": QueryDefinition(
        query_id="Q4_aggs_media_topic",
        question=(
            "¿Cuántos artículos únicos y fragmentos aporta cada medio por temática, y cuál "
            "es la longitud media de sus fragmentos?"
        ),
        description=(
            "Agregación anidada por media -> topic con cardinalidad de artículos y estadísticas."
        ),
        techniques=("size:0", "aggs.terms", "sub-aggs", "cardinality", "avg", "stats"),
        optimization_notes=(
            "Usa size=0 para no serializar hits innecesarios cuando solo interesan métricas "
            "y cardinality sobre article_id para contar noticias reales y no solo chunks."
        ),
        builder=build_q4_aggs_media_topic,
        interpreter=interpret_q4_aggs_media_topic,
    ),
    "Q5_aggs_daily_media": QueryDefinition(
        query_id="Q5_aggs_daily_media",
        question=(
            "¿Cómo ha evolucionado el volumen diario de noticias únicas publicadas por cada "
            "medio en los últimos 14 días?"
        ),
        description=(
            "Histograma diario sobre published_at con sub-agregación por medio."
        ),
        techniques=("bool.filter", "date_histogram", "sub-aggs.terms", "cardinality", "size:0"),
        optimization_notes=(
            "Acota la ventana temporal con range en filter antes de agregar y fija size=0 "
            "y min_doc_count=1."
        ),
        builder=build_q5_aggs_daily_media,
        interpreter=interpret_q5_aggs_daily_media,
    ),
    "Q6_text_paginated_optimized": QueryDefinition(
        query_id="Q6_text_paginated_optimized",
        question=(
            "¿Cómo paginar de forma estable noticias sobre 'inteligencia artificial' "
            "ordenando por fecha sin transferir los vectores de 1024 dimensiones?"
        ),
        description=(
            "Búsqueda multi-campo paginada con _source selectivo, desempate determinista y search_after."
        ),
        techniques=("multi_match", "_source.includes/excludes", "sort", "from/size", "search_after"),
        optimization_notes=(
            "Excluye embedding y chunk_text del _source devuelto y usa desempate único "
            "(published_at desc + chunk_id asc) compatible con search_after."
        ),
        builder=build_q6_text_paginated_optimized,
        interpreter=interpret_q6_text_paginated_optimized,
    ),
}


def list_query_definitions() -> list[QueryDefinition]:
    """Return all registered query definitions in catalog order."""
    return list(QUERY_CATALOG.values())


def get_query_definition(query_id: str) -> QueryDefinition:
    """Lookup a query definition by ID, raising ``KeyError`` with valid options if missing."""
    if query_id not in QUERY_CATALOG:
        valid = ", ".join(QUERY_CATALOG.keys())
        raise KeyError(f"Unknown query_id '{query_id}'. Valid options: {valid}")
    return QUERY_CATALOG[query_id]
