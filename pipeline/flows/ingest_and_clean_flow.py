"""Prefect flow orchestrating daily news scraping, Kafka event streaming, RAG cleaning, and Polars processing.

Scheduled twice daily at 10:00 and 17:00 (Europe/Madrid):
1. Runs ``news_scraper.run_once`` (all visible days on initial run, today-only thereafter).
2. Publishes newly scraped raw ``.md`` files to Kafka topic ``raw.articles``.
3. Reconciles any uncleaned ``.md`` files with ``clean_markdown.run_cleaning`` so
   the RAG corpus in ``ingest/files/cleaned/`` is always complete and deduplicated.
4. Transforms, normalizes, deduplicates, and aggregates the cleaned corpus with
   Polars (``polars_pipeline.run_polars_pipeline``), exporting ``articles.parquet``
   and ``polars_summary.json`` under ``ingest/files/processed/``.
5. Persists structured records to PostgreSQL and indexes embeddings into Elasticsearch.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
from typing import Any

from prefect import flow, get_run_logger, task
from prefect.schedules import Cron

from ingest.scraper.news_scraper import (
    DEFAULT_LOGS_DIR,
    DEFAULT_OUTPUT_DIR as DEFAULT_SCRAPE_DIR,
    DEFAULT_URLS_FILE,
    run_once as run_scraper_once,
)
from pipeline.processing.clean_markdown import (
    DEFAULT_OUTPUT_DIR as DEFAULT_CLEANED_DIR,
    discover_markdown_files,
    is_cleaned_output_present,
    run_cleaning,
)
from pipeline.processing.polars_pipeline import (
    DEFAULT_PARQUET_FILENAME,
    DEFAULT_PROCESSED_DIR,
    DEFAULT_SEED_DATA_DIR,
    DEFAULT_SUMMARY_FILENAME,
    run_polars_pipeline,
)
from pipeline.streaming.producers.raw_article_producer import publish_raw_articles
from storage.elastic.sync import sync_parquet_to_elasticsearch
from storage.postgres.db import sync_parquet_to_postgres


@task(name="scrape-news", retries=2, retry_delay_seconds=30)
def scrape_news_task(
    *,
    urls_file: Path = DEFAULT_URLS_FILE,
    output_dir: Path = DEFAULT_SCRAPE_DIR,
    logs_dir: Path = DEFAULT_LOGS_DIR,
    tz_name: str = "Europe/Madrid",
    selected_media: set[str] | None = None,
    limit_per_media: int | None = None,
    workers: int = 4,
    today_only: bool | None = None,
    firecrawl_url: str | None = None,
) -> dict[str, Any]:
    """Run Firecrawl two-phase scraper once and return the run summary."""
    logger = get_run_logger()
    summary = run_scraper_once(
        urls_file=urls_file,
        output_dir=output_dir,
        logs_dir=logs_dir,
        tz_name=tz_name,
        selected_media=selected_media,
        limit_per_media=limit_per_media,
        workers=workers,
        today_only=today_only,
        firecrawl_url=firecrawl_url,
    )
    logger.info(
        "Scrape complete: saved=%s discovered=%s old_date=%s dup=%s errors=%s",
        summary["saved_ok"],
        summary["discovered_unique"],
        summary["skipped_old_date"],
        summary["skipped_duplicate"],
        summary["scrape_errors_count"],
    )
    return summary


@task(name="publish-raw-articles-kafka", retries=2, retry_delay_seconds=10)
def publish_raw_articles_task(
    written_md_files: list[str],
    *,
    input_dir: Path = DEFAULT_SCRAPE_DIR,
    cleaned_dir: Path = DEFAULT_CLEANED_DIR,
    include_uncleaned: bool = True,
    bootstrap_servers: str | None = None,
) -> dict[str, Any]:
    """Publish scraped (and optionally pending uncleaned) ``.md`` files to Kafka."""
    logger = get_run_logger()
    paths_by_str: dict[str, Path] = {}
    for raw in written_md_files:
        p = Path(raw)
        if p.exists():
            paths_by_str[str(p.resolve())] = p

    if include_uncleaned:
        for p in discover_markdown_files(input_dir):
            rel = p.relative_to(input_dir)
            if not is_cleaned_output_present(cleaned_dir, rel):
                paths_by_str.setdefault(str(p.resolve()), p)

    targets = list(paths_by_str.values())
    res = publish_raw_articles(
        targets,
        input_dir=input_dir,
        bootstrap_servers=bootstrap_servers,
    )
    logger.info(
        "Kafka publish complete: queued=%s published=%s errors=%s",
        res["queued"],
        res["published"],
        res.get("errors_count", 0),
    )
    return res


@task(name="reconcile-clean-markdown", retries=1, retry_delay_seconds=10)
def reconcile_clean_markdown_task(
    *,
    input_dir: Path = DEFAULT_SCRAPE_DIR,
    output_dir: Path = DEFAULT_CLEANED_DIR,
    min_words: int = 25,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Idempotently clean any remaining ``.md`` files not yet processed by the Kafka consumer."""
    logger = get_run_logger()
    summary = run_cleaning(
        input_dir=input_dir,
        output_dir=output_dir,
        min_words=min_words,
        overwrite=overwrite,
    )
    logger.info(
        "Markdown cleaning reconciliation: processed=%s skipped_existing=%s skipped_dup=%s skipped_non_ed=%s",
        summary["processed"],
        summary["skipped_existing"],
        summary["skipped_duplicate"],
        summary["skipped_non_editorial"],
    )
    return summary


@task(name="transform-articles-polars", retries=1, retry_delay_seconds=10)
def transform_articles_polars_task(
    *,
    cleaned_dir: Path = DEFAULT_CLEANED_DIR,
    seed_data_dir: Path | None = DEFAULT_SEED_DATA_DIR,
    include_seed_data: bool = True,
    output_dir: Path = DEFAULT_PROCESSED_DIR,
    selected_media: set[str] | None = None,
    min_words: int = 25,
) -> dict[str, Any]:
    """Normalize, deduplicate, and aggregate cleaned articles into Parquet using Polars."""
    logger = get_run_logger()
    summary = run_polars_pipeline(
        cleaned_dir=cleaned_dir,
        seed_data_dir=seed_data_dir,
        include_seed_data=include_seed_data,
        output_dir=output_dir,
        selected_media=selected_media,
        min_words=min_words,
    )
    logger.info(
        "Polars transformation complete: in=%s filtered=%s dedup=%s out=%s -> %s",
        summary["input_rows"],
        summary["filtered_non_editorial_or_short"],
        summary["deduplicated_rows"],
        summary["output_rows"],
        summary["output_parquet"],
    )
    return summary


@task(name="persist-articles-postgres", retries=2, retry_delay_seconds=15)
def persist_articles_postgres_task(
    *,
    parquet_path: Path = DEFAULT_PROCESSED_DIR / DEFAULT_PARQUET_FILENAME,
    summary_path: Path | None = DEFAULT_PROCESSED_DIR / DEFAULT_SUMMARY_FILENAME,
    init_schema: bool = True,
) -> dict[str, Any]:
    """Persist the Polars-validated Parquet dataset into structured PostgreSQL tables."""
    logger = get_run_logger()
    pg_summary = sync_parquet_to_postgres(
        parquet_path=parquet_path,
        summary_path=summary_path,
        init_schema=init_schema,
    )
    logger.info(
        "PostgreSQL persistence complete: upserted=%s authors_linked=%s tags_linked=%s (%sms)",
        pg_summary["upserted_articles"],
        pg_summary["authors_linked"],
        pg_summary["tags_linked"],
        pg_summary["duration_ms"],
    )
    return pg_summary


@task(name="index-embeddings-elasticsearch", retries=2, retry_delay_seconds=15)
def index_embeddings_elasticsearch_task(
    *,
    parquet_path: Path = DEFAULT_PROCESSED_DIR / DEFAULT_PARQUET_FILENAME,
    index_name: str | None = None,
    skip_existing: bool = True,
) -> dict[str, Any]:
    """Embed new articles via vLLM and bulk-index into Elasticsearch."""
    logger = get_run_logger()
    es_summary = sync_parquet_to_elasticsearch(
        parquet_path=parquet_path,
        index_name=index_name,
        skip_existing=skip_existing,
    )
    logger.info(
        "Elasticsearch indexing complete: new_articles=%s skipped=%s chunks=%s (%sms)",
        es_summary.get("new_articles_processed", 0),
        es_summary["skipped_existing"],
        es_summary["indexed_chunks"],
        es_summary.get("duration_ms", 0),
    )
    return es_summary


@flow(name="egia-daily-news-pipeline")
def daily_news_ingest_and_clean_flow(
    selected_media: list[str] | None = None,
    limit_per_media: int | None = None,
    workers: int = 4,
    today_only: bool | None = None,
    overwrite_cleaned: bool = False,
    include_seed_data: bool = True,
    min_words: int = 25,
    persist_to_postgres: bool = True,
    index_to_elasticsearch: bool = True,
) -> dict[str, Any]:
    """End-to-end Prefect flow: scrape -> Kafka -> clean Markdown -> Polars Parquet -> PostgreSQL -> Elasticsearch."""
    firecrawl_url = os.getenv("FIRECRAWL_BASE_URL")
    bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS")
    media_filter = set(selected_media) if selected_media else None

    scrape_summary = scrape_news_task(
        selected_media=media_filter,
        limit_per_media=limit_per_media,
        workers=workers,
        today_only=today_only,
        firecrawl_url=firecrawl_url,
    )

    written_files = list(scrape_summary.get("written_md_files", []))
    kafka_summary = publish_raw_articles_task(
        written_files,
        bootstrap_servers=bootstrap_servers,
    )

    clean_summary = reconcile_clean_markdown_task(
        min_words=min_words,
        overwrite=overwrite_cleaned,
    )

    polars_summary = transform_articles_polars_task(
        include_seed_data=include_seed_data,
        selected_media=media_filter,
        min_words=min_words,
    )

    postgres_summary: dict[str, Any]
    if persist_to_postgres:
        postgres_summary = persist_articles_postgres_task(
            parquet_path=Path(polars_summary["output_parquet"]),
            summary_path=Path(polars_summary["output_summary"]),
            init_schema=True,
        )
    else:
        postgres_summary = {"skipped": True}

    es_summary: dict[str, Any]
    if index_to_elasticsearch:
        es_summary = index_embeddings_elasticsearch_task(
            parquet_path=Path(polars_summary["output_parquet"]),
        )
    else:
        es_summary = {"skipped": True}

    return {
        "scrape": {
            "initial_run": scrape_summary["initial_run"],
            "today_only": scrape_summary["today_only"],
            "saved_ok": scrape_summary["saved_ok"],
            "skipped_old_date": scrape_summary["skipped_old_date"],
            "skipped_duplicate": scrape_summary["skipped_duplicate"],
            "scrape_errors_count": scrape_summary["scrape_errors_count"],
        },
        "kafka": kafka_summary,
        "cleaning": {
            "processed": clean_summary["processed"],
            "skipped_existing": clean_summary["skipped_existing"],
            "skipped_duplicate": clean_summary["skipped_duplicate"],
            "skipped_non_editorial": clean_summary["skipped_non_editorial"],
            "errors_count": clean_summary["errors_count"],
        },
        "polars": {
            "input_rows": polars_summary["input_rows"],
            "filtered_non_editorial_or_short": polars_summary["filtered_non_editorial_or_short"],
            "deduplicated_rows": polars_summary["deduplicated_rows"],
            "output_rows": polars_summary["output_rows"],
            "total_words": polars_summary["total_words"],
            "avg_word_count": polars_summary["avg_word_count"],
            "output_parquet": polars_summary["output_parquet"],
        },
        "postgres": postgres_summary,
        "elasticsearch": es_summary,
    }


def bootstrap_existing_corpus(
    *,
    parquet_path: Path = DEFAULT_PROCESSED_DIR / DEFAULT_PARQUET_FILENAME,
    summary_path: Path = DEFAULT_PROCESSED_DIR / DEFAULT_SUMMARY_FILENAME,
    include_seed_data: bool = True,
    persist_to_postgres: bool = True,
    index_to_elasticsearch: bool = True,
) -> dict[str, Any]:
    """Idempotently sync already-processed articles to PostgreSQL and Elasticsearch at startup."""
    log = logging.getLogger("egia.bootstrap")
    result: dict[str, Any] = {}

    if not parquet_path.exists():
        log.info("Parquet dataset not found at %s; building from cleaned Markdown...", parquet_path)
        result["polars"] = run_polars_pipeline(
            cleaned_dir=DEFAULT_CLEANED_DIR,
            seed_data_dir=DEFAULT_SEED_DATA_DIR,
            include_seed_data=include_seed_data,
            output_dir=parquet_path.parent,
        )

    if not parquet_path.exists():
        log.warning("Skipping initial bootstrap: no Parquet file available at %s", parquet_path)
        return result

    if persist_to_postgres:
        try:
            pg_res = sync_parquet_to_postgres(
                parquet_path=parquet_path,
                summary_path=summary_path if summary_path.exists() else None,
                init_schema=True,
            )
            result["postgres"] = pg_res
            log.info("Bootstrap PostgreSQL sync complete: %s", pg_res)
        except Exception as exc:
            log.exception("Bootstrap PostgreSQL sync failed (schedule will still start): %s", exc)
            result["postgres_error"] = str(exc)

    if index_to_elasticsearch:
        try:
            es_res = sync_parquet_to_elasticsearch(
                parquet_path=parquet_path,
                skip_existing=True,
            )
            result["elasticsearch"] = es_res
            log.info("Bootstrap Elasticsearch sync complete: %s", es_res)
        except Exception as exc:
            log.exception("Bootstrap Elasticsearch sync failed (schedule will still start): %s", exc)
            result["elasticsearch_error"] = str(exc)

    return result


def serve_daily_schedule() -> None:
    """Register and serve the 10:00 and 17:00 Europe/Madrid Prefect schedule."""
    daily_news_ingest_and_clean_flow.serve(
        name="egia-daily-10-17-madrid",
        schedules=[
            Cron("0 10 * * *", timezone="Europe/Madrid"),
            Cron("0 17 * * *", timezone="Europe/Madrid"),
        ],
        tags=["egia", "ingest", "kafka", "rag"],
    )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="egIA Prefect news & cleaning pipeline.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run-now", action="store_true", help="Run the flow once immediately.")
    mode.add_argument(
        "--serve",
        action="store_true",
        help="Serve the Prefect deployment scheduled at 10:00 and 17:00 Europe/Madrid.",
    )
    parser.add_argument(
        "--bootstrap",
        action="store_true",
        help="With --serve, sync existing Parquet/cleaned articles to Postgres & ES before waiting for cron.",
    )
    parser.add_argument("--media", nargs="+", help="Optional media keys filter for --run-now.")
    parser.add_argument("--limit-per-media", type=int, default=None)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--overwrite-cleaned", action="store_true")
    parser.add_argument("--no-seed", action="store_true", help="Exclude data/<media>/ seed files from Polars.")
    parser.add_argument(
        "--skip-postgres",
        action="store_true",
        help="Skip PostgreSQL persistence after Polars Parquet export.",
    )
    parser.add_argument(
        "--skip-elasticsearch",
        action="store_true",
        help="Skip Elasticsearch embedding & indexing after Polars Parquet export.",
    )
    args = parser.parse_args(argv)

    if args.serve:
        if args.bootstrap:
            bootstrap_existing_corpus(
                include_seed_data=not args.no_seed,
                persist_to_postgres=not args.skip_postgres,
                index_to_elasticsearch=not args.skip_elasticsearch,
            )
        serve_daily_schedule()
        return 0

    result = daily_news_ingest_and_clean_flow(
        selected_media=args.media,
        limit_per_media=args.limit_per_media,
        workers=args.workers,
        overwrite_cleaned=args.overwrite_cleaned,
        include_seed_data=not args.no_seed,
        persist_to_postgres=not args.skip_postgres,
        index_to_elasticsearch=not args.skip_elasticsearch,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())