"""PostgreSQL connection, schema initialization, and Polars bulk persistence for egIA."""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import polars as pl
import psycopg
from psycopg.types.json import Jsonb

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INIT_DIR = Path(__file__).resolve().parent / "init"
DEFAULT_PARQUET_PATH = PROJECT_ROOT / "ingest" / "files" / "processed" / "articles.parquet"
DEFAULT_SUMMARY_PATH = PROJECT_ROOT / "ingest" / "files" / "processed" / "polars_summary.json"


@dataclass(frozen=True, slots=True)
class PostgresConfig:
    """Connection parameters for the egIA PostgreSQL database."""

    host: str = "localhost"
    port: int = 5432
    dbname: str = "egia"
    user: str = "egia"
    password: str = ""
    database_url: str | None = None

    @classmethod
    def from_env(cls) -> PostgresConfig:
        url = os.getenv("EGIA_DATABASE_URL") or None
        return cls(
            host=os.getenv("EGIA_POSTGRES_HOST") or "localhost",
            port=int(os.getenv("EGIA_POSTGRES_PORT") or "5432"),
            dbname=os.getenv("EGIA_POSTGRES_DB") or "egia",
            user=os.getenv("EGIA_POSTGRES_USER") or "egia",
            password=os.getenv("EGIA_POSTGRES_PASSWORD") or "",
            database_url=url,
        )

    def connect_kwargs(self) -> dict[str, Any]:
        if self.database_url:
            return {"conninfo": self.database_url}
        if not self.password:
            raise ValueError(
                "EGIA_POSTGRES_PASSWORD (or EGIA_DATABASE_URL) must be set in the environment."
            )
        return {
            "host": self.host,
            "port": self.port,
            "dbname": self.dbname,
            "user": self.user,
            "password": self.password,
        }


def get_connection(config: PostgresConfig | None = None) -> psycopg.Connection[Any]:
    """Open a ``psycopg`` connection using ``PostgresConfig.from_env()`` by default."""
    cfg = config or PostgresConfig.from_env()
    return psycopg.connect(**cfg.connect_kwargs())


def ensure_schema(
    conn: psycopg.Connection[Any],
    *,
    init_dir: Path = DEFAULT_INIT_DIR,
) -> list[str]:
    """Execute SQL initialization scripts idempotently in sorted filename order."""
    executed: list[str] = []
    if not init_dir.exists():
        return executed
    sql_files = sorted(init_dir.glob("*.sql"))
    with conn.transaction():
        with conn.cursor() as cur:
            for sql_file in sql_files:
                cur.execute(sql_file.read_text(encoding="utf-8"))
                executed.append(sql_file.name)
    return executed


def normalize_title(title: str) -> str:
    """Normalize article title matching ``polars_pipeline.py`` deduplication rules."""
    cleaned = re.sub(r"[^a-z0-9áéíóúüñ]+", " ", title.lower()).strip()
    return cleaned or title.strip().lower()


def normalize_author(name: str) -> str:
    """Canonical key for author deduplication."""
    return re.sub(r"\s+", " ", name.strip().lower())


def normalize_tag_slug(name: str) -> str:
    """Canonical URL-safe slug for tag deduplication."""
    slug = re.sub(r"[^a-z0-9áéíóúüñ]+", "-", name.strip().lower()).strip("-")
    return slug or name.strip().lower()


def _dedupe_article_list_items(
    raw_items: list[str] | None,
    key_fn: Any,
) -> list[tuple[str, str]]:
    """Return ordered ``[(display_value, normalized_key), ...]`` without duplicates."""
    if not raw_items:
        return []
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for item in raw_items:
        display = str(item).strip()
        if not display:
            continue
        key = key_fn(display)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append((display[:255], key[:255]))
    return out


def prepare_relational_batch(df: pl.DataFrame) -> dict[str, Any]:
    """Split a Polars articles DataFrame into normalized rows for PostgreSQL tables."""
    article_rows: list[tuple[Any, ...]] = []
    author_catalog: dict[str, str] = {}
    article_author_links: list[tuple[str, str, int]] = []
    tag_catalog: dict[str, str] = {}
    article_tag_links: list[tuple[str, str]] = []
    article_source_links: list[tuple[str, str]] = []

    for row in df.to_dicts():
        article_id = str(row["article_id"]).strip()
        title = str(row["title"]).strip()
        title_norm = normalize_title(title)
        media_slug = str(row["media"]).strip().lower()
        topic_slug = str(row.get("topic") or "actualidad").strip().lower()

        dedup_authors = _dedupe_article_list_items(row.get("authors"), normalize_author)
        for order_idx, (display_name, name_norm) in enumerate(dedup_authors, start=1):
            author_catalog.setdefault(name_norm, display_name)
            article_author_links.append((article_id, name_norm, order_idx))

        dedup_tags = _dedupe_article_list_items(row.get("tags"), normalize_tag_slug)
        for display_name, slug in dedup_tags:
            tag_catalog.setdefault(slug, display_name)
            article_tag_links.append((article_id, slug))

        seen_global_urls: set[str] = set()
        for g_url in row.get("source_global_urls") or []:
            cleaned_url = str(g_url).strip()
            if cleaned_url.startswith(("http://", "https://")) and cleaned_url not in seen_global_urls:
                seen_global_urls.add(cleaned_url)
                article_source_links.append((article_id, cleaned_url))

        article_rows.append(
            (
                article_id,
                media_slug,
                topic_slug,
                row.get("section"),
                title,
                title_norm,
                row.get("description"),
                str(row["url"]).strip(),
                str(row.get("language") or "es").strip().lower(),
                row.get("image_url"),
                str(row["source_origin"]).strip(),
                str(row["source_path"]).strip(),
                str(row["body"]).strip(),
                row.get("published_at_utc"),
                row.get("modified_at_utc"),
                row.get("scraped_at_utc"),
                row.get("cleaned_at_utc"),
                row.get("published_date"),
                row.get("published_year"),
                row.get("published_month"),
                int(row["word_count"]),
                int(row["char_count"]),
                int(row["paragraph_count"]),
                len(dedup_authors),
                len(dedup_tags),
                len(dedup_authors) > 0,
                len(dedup_tags) > 0,
            )
        )

    return {
        "articles": article_rows,
        "authors": [(name, norm) for norm, name in author_catalog.items()],
        "article_authors": article_author_links,
        "tags": [(name, slug) for slug, name in tag_catalog.items()],
        "article_tags": article_tag_links,
        "article_source_urls": article_source_links,
    }


def _copy_rows(
    cur: psycopg.Cursor[Any],
    sql_copy: str,
    rows: list[tuple[Any, ...]],
) -> None:
    if not rows:
        return
    with cur.copy(sql_copy) as copy:
        for row in rows:
            copy.write_row(row)


def sync_polars_dataframe(
    df: pl.DataFrame,
    *,
    conn: psycopg.Connection[Any] | None = None,
    config: PostgresConfig | None = None,
    summary: dict[str, Any] | None = None,
    source_parquet: str | None = None,
    init_schema: bool = False,
) -> dict[str, Any]:
    """Persist a validated Polars DataFrame into PostgreSQL via idempotent bulk upsert."""
    started = time.perf_counter()
    owns_conn = conn is None
    active_conn = conn or get_connection(config)

    try:
        if init_schema:
            ensure_schema(active_conn)

        if df.height == 0:
            duration_ms = int((time.perf_counter() - started) * 1000)
            if summary is not None:
                _record_pipeline_run(
                    active_conn,
                    summary=summary,
                    source_parquet=source_parquet,
                    upserted_rows=0,
                    duration_ms=duration_ms,
                )
            return {
                "upserted_articles": 0,
                "authors_upserted": 0,
                "authors_linked": 0,
                "tags_upserted": 0,
                "tags_linked": 0,
                "source_urls_linked": 0,
                "duration_ms": duration_ms,
            }

        batch = prepare_relational_batch(df)

        with active_conn.transaction():
            with active_conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TEMP TABLE tmp_articles (
                        article_id       VARCHAR(64) NOT NULL,
                        media_slug       VARCHAR(64) NOT NULL,
                        topic_slug       VARCHAR(64) NOT NULL,
                        section          VARCHAR(128),
                        title            TEXT NOT NULL,
                        title_norm       TEXT NOT NULL,
                        description      TEXT,
                        url              TEXT NOT NULL,
                        language         VARCHAR(8) NOT NULL,
                        image_url        TEXT,
                        source_origin    VARCHAR(16) NOT NULL,
                        source_path      TEXT NOT NULL,
                        body             TEXT NOT NULL,
                        published_at_utc TIMESTAMPTZ,
                        modified_at_utc  TIMESTAMPTZ,
                        scraped_at_utc   TIMESTAMPTZ,
                        cleaned_at_utc   TIMESTAMPTZ,
                        published_date   DATE,
                        published_year   SMALLINT,
                        published_month  SMALLINT,
                        word_count       INTEGER NOT NULL,
                        char_count       INTEGER NOT NULL,
                        paragraph_count  INTEGER NOT NULL,
                        author_count     SMALLINT NOT NULL,
                        tag_count        SMALLINT NOT NULL,
                        has_author       BOOLEAN NOT NULL,
                        has_tags         BOOLEAN NOT NULL
                    ) ON COMMIT DROP;
                    """
                )

                _copy_rows(
                    cur,
                    """
                    COPY tmp_articles (
                        article_id, media_slug, topic_slug, section, title, title_norm,
                        description, url, language, image_url, source_origin, source_path,
                        body, published_at_utc, modified_at_utc, scraped_at_utc,
                        cleaned_at_utc, published_date, published_year, published_month,
                        word_count, char_count, paragraph_count, author_count,
                        tag_count, has_author, has_tags
                    ) FROM STDIN
                    """,
                    batch["articles"],
                )

                # Garantizar existencia de cualquier medio o tema nuevo antes de los JOIN
                cur.execute(
                    """
                    INSERT INTO media_sources (slug, display_name)
                    SELECT DISTINCT media_slug, media_slug
                    FROM tmp_articles
                    ON CONFLICT (slug) DO NOTHING;
                    """
                )
                cur.execute(
                    """
                    INSERT INTO topics (slug, display_name)
                    SELECT DISTINCT topic_slug, INITCAP(REPLACE(topic_slug, '_', ' '))
                    FROM tmp_articles
                    ON CONFLICT (slug) DO NOTHING;
                    """
                )

                # Evitar colisiones con registros antiguos si un artículo cambió de article_id
                # manteniendo la misma URL o el mismo (media_id, title_norm).
                cur.execute(
                    """
                    DELETE FROM articles a
                    USING tmp_articles t
                    JOIN media_sources m ON m.slug = t.media_slug
                    WHERE a.article_id <> t.article_id
                      AND (
                          a.url = t.url
                          OR (a.media_id = m.media_id AND a.title_norm = t.title_norm)
                      );
                    """
                )

                cur.execute(
                    """
                    INSERT INTO articles (
                        article_id, media_id, topic_id, section, title, title_norm,
                        description, url, language, image_url, source_origin, source_path,
                        body, published_at_utc, modified_at_utc, scraped_at_utc,
                        cleaned_at_utc, published_date, published_year, published_month,
                        word_count, char_count, paragraph_count, author_count,
                        tag_count, has_author, has_tags
                    )
                    SELECT
                        t.article_id, m.media_id, tp.topic_id, t.section, t.title, t.title_norm,
                        t.description, t.url, t.language, t.image_url, t.source_origin, t.source_path,
                        t.body, t.published_at_utc, t.modified_at_utc, t.scraped_at_utc,
                        t.cleaned_at_utc, t.published_date, t.published_year, t.published_month,
                        t.word_count, t.char_count, t.paragraph_count, t.author_count,
                        t.tag_count, t.has_author, t.has_tags
                    FROM tmp_articles t
                    JOIN media_sources m ON m.slug = t.media_slug
                    JOIN topics tp ON tp.slug = t.topic_slug
                    ON CONFLICT (article_id) DO UPDATE SET
                        media_id         = EXCLUDED.media_id,
                        topic_id         = EXCLUDED.topic_id,
                        section          = EXCLUDED.section,
                        title            = EXCLUDED.title,
                        title_norm       = EXCLUDED.title_norm,
                        description      = EXCLUDED.description,
                        url              = EXCLUDED.url,
                        language         = EXCLUDED.language,
                        image_url        = EXCLUDED.image_url,
                        source_origin    = EXCLUDED.source_origin,
                        source_path      = EXCLUDED.source_path,
                        body             = EXCLUDED.body,
                        published_at_utc = EXCLUDED.published_at_utc,
                        modified_at_utc  = EXCLUDED.modified_at_utc,
                        scraped_at_utc   = EXCLUDED.scraped_at_utc,
                        cleaned_at_utc   = EXCLUDED.cleaned_at_utc,
                        published_date   = EXCLUDED.published_date,
                        published_year   = EXCLUDED.published_year,
                        published_month  = EXCLUDED.published_month,
                        word_count       = EXCLUDED.word_count,
                        char_count       = EXCLUDED.char_count,
                        paragraph_count  = EXCLUDED.paragraph_count,
                        author_count     = EXCLUDED.author_count,
                        tag_count        = EXCLUDED.tag_count,
                        has_author       = EXCLUDED.has_author,
                        has_tags         = EXCLUDED.has_tags;
                    """
                )

                # Sincronizar autores (N:M)
                cur.execute(
                    """
                    CREATE TEMP TABLE tmp_authors (
                        name      VARCHAR(255) NOT NULL,
                        name_norm VARCHAR(255) NOT NULL
                    ) ON COMMIT DROP;
                    CREATE TEMP TABLE tmp_article_authors (
                        article_id   VARCHAR(64) NOT NULL,
                        name_norm    VARCHAR(255) NOT NULL,
                        author_order SMALLINT NOT NULL
                    ) ON COMMIT DROP;
                    """
                )
                _copy_rows(cur, "COPY tmp_authors (name, name_norm) FROM STDIN", batch["authors"])
                _copy_rows(
                    cur,
                    "COPY tmp_article_authors (article_id, name_norm, author_order) FROM STDIN",
                    batch["article_authors"],
                )
                cur.execute(
                    """
                    INSERT INTO authors (name, name_norm)
                    SELECT name, name_norm FROM tmp_authors
                    ON CONFLICT (name_norm) DO NOTHING;
                    """
                )
                cur.execute(
                    """
                    DELETE FROM article_authors aa
                    USING tmp_articles t
                    WHERE aa.article_id = t.article_id;
                    """
                )
                cur.execute(
                    """
                    INSERT INTO article_authors (article_id, author_id, author_order)
                    SELECT taa.article_id, au.author_id, taa.author_order
                    FROM tmp_article_authors taa
                    JOIN authors au ON au.name_norm = taa.name_norm
                    ON CONFLICT (article_id, author_id) DO UPDATE
                        SET author_order = EXCLUDED.author_order;
                    """
                )

                # Sincronizar etiquetas (N:M)
                cur.execute(
                    """
                    CREATE TEMP TABLE tmp_tags (
                        name VARCHAR(255) NOT NULL,
                        slug VARCHAR(255) NOT NULL
                    ) ON COMMIT DROP;
                    CREATE TEMP TABLE tmp_article_tags (
                        article_id VARCHAR(64) NOT NULL,
                        slug       VARCHAR(255) NOT NULL
                    ) ON COMMIT DROP;
                    """
                )
                _copy_rows(cur, "COPY tmp_tags (name, slug) FROM STDIN", batch["tags"])
                _copy_rows(
                    cur,
                    "COPY tmp_article_tags (article_id, slug) FROM STDIN",
                    batch["article_tags"],
                )
                cur.execute(
                    """
                    INSERT INTO tags (name, slug)
                    SELECT name, slug FROM tmp_tags
                    ON CONFLICT (slug) DO NOTHING;
                    """
                )
                cur.execute(
                    """
                    DELETE FROM article_tags atg
                    USING tmp_articles t
                    WHERE atg.article_id = t.article_id;
                    """
                )
                cur.execute(
                    """
                    INSERT INTO article_tags (article_id, tag_id)
                    SELECT tat.article_id, tg.tag_id
                    FROM tmp_article_tags tat
                    JOIN tags tg ON tg.slug = tat.slug
                    ON CONFLICT (article_id, tag_id) DO NOTHING;
                    """
                )

                # Sincronizar URLs globales de origen (1:N)
                cur.execute(
                    """
                    CREATE TEMP TABLE tmp_article_source_urls (
                        article_id VARCHAR(64) NOT NULL,
                        global_url TEXT NOT NULL
                    ) ON COMMIT DROP;
                    """
                )
                _copy_rows(
                    cur,
                    "COPY tmp_article_source_urls (article_id, global_url) FROM STDIN",
                    batch["article_source_urls"],
                )
                cur.execute(
                    """
                    DELETE FROM article_source_urls asu
                    USING tmp_articles t
                    WHERE asu.article_id = t.article_id;
                    """
                )
                cur.execute(
                    """
                    INSERT INTO article_source_urls (article_id, global_url)
                    SELECT article_id, global_url FROM tmp_article_source_urls
                    ON CONFLICT (article_id, global_url) DO NOTHING;
                    """
                )

        duration_ms = int((time.perf_counter() - started) * 1000)
        upserted = len(batch["articles"])
        if summary is not None:
            _record_pipeline_run(
                active_conn,
                summary=summary,
                source_parquet=source_parquet,
                upserted_rows=upserted,
                duration_ms=duration_ms,
            )

        return {
            "upserted_articles": upserted,
            "authors_upserted": len(batch["authors"]),
            "authors_linked": len(batch["article_authors"]),
            "tags_upserted": len(batch["tags"]),
            "tags_linked": len(batch["article_tags"]),
            "source_urls_linked": len(batch["article_source_urls"]),
            "duration_ms": duration_ms,
        }
    finally:
        if owns_conn:
            active_conn.close()


def _record_pipeline_run(
    conn: psycopg.Connection[Any],
    *,
    summary: dict[str, Any],
    source_parquet: str | None,
    upserted_rows: int,
    duration_ms: int,
) -> None:
    ran_at_raw = summary.get("ran_at_utc")
    ran_at = (
        datetime.fromisoformat(str(ran_at_raw).replace("Z", "+00:00"))
        if ran_at_raw
        else datetime.now(timezone.utc)
    )
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO pipeline_runs (
                    ran_at_utc, source_parquet, input_rows, filtered_rows,
                    deduplicated_rows, output_rows, upserted_rows, duration_ms, summary_json
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    ran_at,
                    source_parquet or summary.get("output_parquet"),
                    int(summary.get("input_rows", upserted_rows)),
                    int(summary.get("filtered_non_editorial_or_short", 0)),
                    int(summary.get("deduplicated_rows", 0)),
                    int(summary.get("output_rows", upserted_rows)),
                    upserted_rows,
                    duration_ms,
                    Jsonb(summary),
                ),
            )


def sync_parquet_to_postgres(
    parquet_path: Path = DEFAULT_PARQUET_PATH,
    *,
    summary_path: Path | None = DEFAULT_SUMMARY_PATH,
    config: PostgresConfig | None = None,
    init_schema: bool = False,
) -> dict[str, Any]:
    """Read a Polars Parquet dataset and load it into PostgreSQL."""
    df = pl.read_parquet(parquet_path)
    summary: dict[str, Any] | None = None
    if summary_path is not None and summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    return sync_polars_dataframe(
        df,
        config=config,
        summary=summary,
        source_parquet=str(parquet_path),
        init_schema=init_schema,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Load Polars-validated articles Parquet into PostgreSQL."
    )
    parser.add_argument("--parquet", type=Path, default=DEFAULT_PARQUET_PATH)
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY_PATH)
    parser.add_argument(
        "--init-schema",
        action="store_true",
        help="Ensure PostgreSQL DDL and seed catalogs before loading.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = sync_parquet_to_postgres(
        parquet_path=args.parquet,
        summary_path=args.summary,
        init_schema=args.init_schema,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
