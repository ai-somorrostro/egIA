"""Parameterized retrieval queries, fact-check persistence, and EXPLAIN benchmarks for egIA."""

from __future__ import annotations

import argparse
import json
from datetime import date
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from storage.postgres.db import PostgresConfig, get_connection


def search_articles_fulltext(
    conn: psycopg.Connection[Any],
    query_text: str,
    *,
    media_slug: str | None = None,
    topic_slug: str | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Rank articles using the GIN-indexed Spanish ``search_vector``."""
    sql = """
        WITH q AS (
            SELECT websearch_to_tsquery('spanish', %(query_text)s) AS tsq
        )
        SELECT
            a.article_id,
            m.slug AS media,
            tp.slug AS topic,
            a.section,
            a.title,
            a.url,
            a.published_at_utc,
            a.word_count,
            ts_rank_cd(a.search_vector, q.tsq) AS rank,
            ts_headline(
                'spanish',
                a.body,
                q.tsq,
                'MaxWords=35, MinWords=15, ShortWord=3, MaxFragments=2'
            ) AS snippet
        FROM articles a
        CROSS JOIN q
        JOIN media_sources m ON m.media_id = a.media_id
        JOIN topics tp ON tp.topic_id = a.topic_id
        WHERE a.search_vector @@ q.tsq
          AND (%(media_slug)s::text IS NULL OR m.slug = %(media_slug)s)
          AND (%(topic_slug)s::text IS NULL OR tp.slug = %(topic_slug)s)
        ORDER BY rank DESC, a.published_at_utc DESC NULLS LAST
        LIMIT %(limit)s;
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            sql,
            {
                "query_text": query_text,
                "media_slug": media_slug,
                "topic_slug": topic_slug,
                "limit": limit,
            },
        )
        return list(cur.fetchall())


def search_articles_similar_title(
    conn: psycopg.Connection[Any],
    title_query: str,
    *,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Fuzzy title search backed by the ``pg_trgm`` GIN index."""
    sql = """
        SELECT
            a.article_id,
            m.slug AS media,
            tp.slug AS topic,
            a.title,
            a.url,
            a.published_at_utc,
            ROUND(similarity(a.title, %(title_query)s)::numeric, 3) AS title_similarity
        FROM articles a
        JOIN media_sources m ON m.media_id = a.media_id
        JOIN topics tp ON tp.topic_id = a.topic_id
        WHERE a.title %% %(title_query)s
        ORDER BY title_similarity DESC, a.published_at_utc DESC NULLS LAST
        LIMIT %(limit)s;
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, {"title_query": title_query, "limit": limit})
        return list(cur.fetchall())


def get_daily_articles_report(
    conn: psycopg.Connection[Any],
    *,
    target_date: date | None = None,
    media_slug: str | None = None,
    topic_slug: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Fetch articles for ``target_date`` (or latest available published_date) using the date index."""
    sql = """
        WITH target AS (
            SELECT COALESCE(
                %(target_date)s::date,
                (SELECT MAX(published_date) FROM articles WHERE published_date IS NOT NULL)
            ) AS day
        )
        SELECT
            a.published_date,
            m.slug AS media,
            tp.slug AS topic,
            a.article_id,
            a.title,
            a.url,
            a.word_count,
            a.published_at_utc
        FROM articles a
        JOIN target ON a.published_date = target.day
        JOIN media_sources m ON m.media_id = a.media_id
        JOIN topics tp ON tp.topic_id = a.topic_id
        WHERE (%(media_slug)s::text IS NULL OR m.slug = %(media_slug)s)
          AND (%(topic_slug)s::text IS NULL OR tp.slug = %(topic_slug)s)
        ORDER BY a.published_at_utc DESC NULLS LAST, m.slug
        LIMIT %(limit)s;
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            sql,
            {
                "target_date": target_date,
                "media_slug": media_slug,
                "topic_slug": topic_slug,
                "limit": limit,
            },
        )
        return list(cur.fetchall())


def get_media_stats(conn: psycopg.Connection[Any]) -> list[dict[str, Any]]:
    """Aggregate article counts, word totals, and latest publication per media outlet."""
    sql = """
        SELECT
            m.slug AS media,
            m.display_name,
            COUNT(a.article_id) AS articles,
            COALESCE(SUM(a.word_count), 0) AS total_words,
            ROUND(AVG(a.word_count)::numeric, 1) AS avg_words,
            MIN(a.published_date) AS oldest_date,
            MAX(a.published_date) AS newest_date
        FROM media_sources m
        LEFT JOIN articles a ON a.media_id = m.media_id
        GROUP BY m.media_id, m.slug, m.display_name
        HAVING COUNT(a.article_id) > 0
        ORDER BY articles DESC, m.slug;
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql)
        return list(cur.fetchall())


def get_top_tags(
    conn: psycopg.Connection[Any],
    *,
    topic_slug: str | None = None,
    limit: int = 15,
) -> list[dict[str, Any]]:
    """Return most frequent tags, optionally filtered by topic."""
    sql = """
        SELECT
            tg.slug,
            tg.name,
            COUNT(DISTINCT atg.article_id) AS article_count
        FROM tags tg
        JOIN article_tags atg ON atg.tag_id = tg.tag_id
        JOIN articles a ON a.article_id = atg.article_id
        JOIN topics tp ON tp.topic_id = a.topic_id
        WHERE (%(topic_slug)s::text IS NULL OR tp.slug = %(topic_slug)s)
        GROUP BY tg.tag_id, tg.slug, tg.name
        ORDER BY article_count DESC, tg.slug
        LIMIT %(limit)s;
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, {"topic_slug": topic_slug, "limit": limit})
        return list(cur.fetchall())


def get_top_authors(
    conn: psycopg.Connection[Any],
    *,
    media_slug: str | None = None,
    limit: int = 15,
) -> list[dict[str, Any]]:
    """Return most prolific authors, optionally filtered by media outlet."""
    sql = """
        SELECT
            au.name,
            COUNT(DISTINCT aa.article_id) AS article_count,
            ROUND(AVG(a.word_count)::numeric, 1) AS avg_words
        FROM authors au
        JOIN article_authors aa ON aa.author_id = au.author_id
        JOIN articles a ON a.article_id = aa.article_id
        JOIN media_sources m ON m.media_id = a.media_id
        WHERE (%(media_slug)s::text IS NULL OR m.slug = %(media_slug)s)
        GROUP BY au.author_id, au.name
        ORDER BY article_count DESC, au.name
        LIMIT %(limit)s;
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, {"media_slug": media_slug, "limit": limit})
        return list(cur.fetchall())


def save_fact_check(
    conn: psycopg.Connection[Any],
    *,
    article_id: str | None,
    claim_text: str,
    verdict: str,
    confidence: float | None = None,
    source_api: str | None = None,
    explanation: str | None = None,
    evidence_urls: list[str] | None = None,
) -> int:
    """Persist a fact-checking verdict linked to an article and return ``fact_check_id``."""
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO fact_checks (
                    article_id, claim_text, verdict, confidence,
                    source_api, explanation, evidence_urls
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING fact_check_id;
                """,
                (
                    article_id,
                    claim_text,
                    verdict,
                    confidence,
                    source_api,
                    explanation,
                    Jsonb(evidence_urls or []),
                ),
            )
            row = cur.fetchone()
            assert row is not None
            return int(row[0])


def get_article_fact_checks(
    conn: psycopg.Connection[Any],
    article_id: str,
) -> list[dict[str, Any]]:
    """Retrieve stored fact checks for a given ``article_id``."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT
                fc.fact_check_id,
                fc.article_id,
                fc.claim_text,
                fc.verdict,
                fc.confidence,
                fc.source_api,
                fc.explanation,
                fc.evidence_urls,
                fc.checked_at
            FROM fact_checks fc
            WHERE fc.article_id = %s
            ORDER BY fc.checked_at DESC;
            """,
            (article_id,),
        )
        return list(cur.fetchall())


def get_articles_metadata_by_ids(
    conn: psycopg.Connection[Any],
    article_ids: list[str],
) -> dict[str, dict[str, Any]]:
    """Fetch normalized source metadata (including ordered authors) for ``article_ids``."""
    cleaned_ids = [aid.strip() for aid in article_ids if aid and aid.strip()]
    if not cleaned_ids:
        return {}

    sql = """
        SELECT
            a.article_id,
            m.slug AS media,
            m.display_name AS media_display_name,
            tp.slug AS topic,
            tp.display_name AS topic_display_name,
            a.section,
            a.title,
            a.description,
            a.url,
            a.language,
            a.image_url,
            a.published_at_utc,
            a.published_date,
            COALESCE(
                ARRAY_AGG(au.name ORDER BY aa.author_order)
                FILTER (WHERE au.name IS NOT NULL),
                ARRAY[]::text[]
            ) AS authors
        FROM articles a
        JOIN media_sources m ON m.media_id = a.media_id
        JOIN topics tp ON tp.topic_id = a.topic_id
        LEFT JOIN article_authors aa ON aa.article_id = a.article_id
        LEFT JOIN authors au ON au.author_id = aa.author_id
        WHERE a.article_id = ANY(%(article_ids)s)
        GROUP BY
            a.article_id,
            m.slug,
            m.display_name,
            tp.slug,
            tp.display_name,
            a.section,
            a.title,
            a.description,
            a.url,
            a.language,
            a.image_url,
            a.published_at_utc,
            a.published_date;
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, {"article_ids": cleaned_ids})
        rows = list(cur.fetchall())

    return {str(row["article_id"]): row for row in rows}


def get_article_detail(
    conn: psycopg.Connection[Any],
    article_id: str,
) -> dict[str, Any] | None:
    """Fetch full article record, authors, tags, and stored fact checks by ``article_id``."""
    sql = """
        SELECT
            a.article_id,
            m.slug AS media,
            m.display_name AS media_display_name,
            tp.slug AS topic,
            tp.display_name AS topic_display_name,
            a.section,
            a.title,
            a.description,
            a.url,
            a.language,
            a.image_url,
            a.body,
            a.published_at_utc,
            a.published_date,
            a.word_count,
            COALESCE(
                (
                    SELECT ARRAY_AGG(au.name ORDER BY aa.author_order)
                    FROM article_authors aa
                    JOIN authors au ON au.author_id = aa.author_id
                    WHERE aa.article_id = a.article_id
                ),
                ARRAY[]::text[]
            ) AS authors,
            COALESCE(
                (
                    SELECT ARRAY_AGG(tg.name ORDER BY tg.name)
                    FROM article_tags atg
                    JOIN tags tg ON tg.tag_id = atg.tag_id
                    WHERE atg.article_id = a.article_id
                ),
                ARRAY[]::text[]
            ) AS tags
        FROM articles a
        JOIN media_sources m ON m.media_id = a.media_id
        JOIN topics tp ON tp.topic_id = a.topic_id
        WHERE a.article_id = %(article_id)s;
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, {"article_id": article_id})
        row = cur.fetchone()
    if row is None:
        return None
    row["fact_checks"] = get_article_fact_checks(conn, article_id)
    return row


def _extract_plan_nodes(node: dict[str, Any], out: list[str] | None = None) -> list[str]:
    nodes = out if out is not None else []
    node_type = node.get("Node Type", "")
    index_name = node.get("Index Name")
    label = f"{node_type} ({index_name})" if index_name else node_type
    if label:
        nodes.append(label)
    for child in node.get("Plans", []):
        _extract_plan_nodes(child, nodes)
    return nodes


def benchmark_queries(
    conn: psycopg.Connection[Any],
    *,
    search_term: str = "vivienda",
    title_probe: str = "desalojo acampada vivienda",
) -> list[dict[str, Any]]:
    """Run ``EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`` across core retrieval patterns."""
    queries: list[tuple[str, str, tuple[Any, ...]]] = [
        (
            "fulltext_search_gin",
            """
            SELECT a.article_id, m.slug, a.title,
                   ts_rank_cd(a.search_vector, websearch_to_tsquery('spanish', %s)) AS rank
            FROM articles a
            JOIN media_sources m ON m.media_id = a.media_id
            WHERE a.search_vector @@ websearch_to_tsquery('spanish', %s)
            ORDER BY rank DESC
            LIMIT 10
            """,
            (search_term, search_term),
        ),
        (
            "trigram_title_similarity",
            """
            SELECT a.article_id, a.title, similarity(a.title, %s) AS sim
            FROM articles a
            WHERE a.title %% %s
            ORDER BY sim DESC
            LIMIT 10
            """,
            (title_probe, title_probe),
        ),
        (
            "latest_by_media_btree",
            """
            SELECT a.article_id, a.title, a.published_at_utc
            FROM articles a
            JOIN media_sources m ON m.media_id = a.media_id
            WHERE m.slug = %s
            ORDER BY a.published_at_utc DESC NULLS LAST
            LIMIT 20
            """,
            ("20minutos",),
        ),
        (
            "daily_report_partial_date_idx",
            """
            SELECT a.article_id, m.slug, tp.slug, a.title
            FROM articles a
            JOIN media_sources m ON m.media_id = a.media_id
            JOIN topics tp ON tp.topic_id = a.topic_id
            WHERE a.published_date = (SELECT MAX(published_date) FROM articles WHERE published_date IS NOT NULL)
            ORDER BY a.published_at_utc DESC NULLS LAST
            LIMIT 50
            """,
            (),
        ),
        (
            "top_tags_inverted_idx",
            """
            SELECT tg.slug, COUNT(*) AS articles
            FROM tags tg
            JOIN article_tags atg ON atg.tag_id = tg.tag_id
            GROUP BY tg.tag_id, tg.slug
            ORDER BY articles DESC
            LIMIT 15
            """,
            (),
        ),
    ]

    results: list[dict[str, Any]] = []
    with conn.cursor() as cur:
        # Asegurar estadísticas actualizadas para el planificador
        cur.execute("ANALYZE;")
        for name, sql, params in queries:
            cur.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}", params)
            payload = cur.fetchone()[0][0]
            plan = payload["Plan"]
            results.append(
                {
                    "query": name,
                    "execution_time_ms": round(float(payload["Execution Time"]), 3),
                    "planning_time_ms": round(float(payload["Planning Time"]), 3),
                    "actual_rows": int(plan.get("Actual Rows", 0)),
                    "plan_nodes": _extract_plan_nodes(plan),
                }
            )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run egIA PostgreSQL queries and benchmarks.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--search", help="Full-text search query in Spanish.")
    mode.add_argument("--similar-title", help="Trigram fuzzy search over article titles.")
    mode.add_argument("--daily", action="store_true", help="Show daily articles report.")
    mode.add_argument("--media-stats", action="store_true", help="Show aggregated stats per media.")
    mode.add_argument("--top-tags", action="store_true", help="Show top tags.")
    mode.add_argument("--top-authors", action="store_true", help="Show top authors.")
    mode.add_argument("--benchmark", action="store_true", help="Run EXPLAIN ANALYZE benchmarks.")
    parser.add_argument("--media", default=None)
    parser.add_argument("--topic", default=None)
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args(argv)

    with get_connection(PostgresConfig.from_env()) as conn:
        if args.search:
            out: Any = search_articles_fulltext(
                conn, args.search, media_slug=args.media, topic_slug=args.topic, limit=args.limit
            )
        elif args.similar_title:
            out = search_articles_similar_title(conn, args.similar_title, limit=args.limit)
        elif args.daily:
            out = get_daily_articles_report(conn, limit=args.limit)
        elif args.media_stats:
            out = get_media_stats(conn)
        elif args.top_tags:
            out = get_top_tags(conn, topic_slug=args.topic, limit=args.limit)
        elif args.top_authors:
            out = get_top_authors(conn, media_slug=args.media, limit=args.limit)
        else:
            out = benchmark_queries(conn)

    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
