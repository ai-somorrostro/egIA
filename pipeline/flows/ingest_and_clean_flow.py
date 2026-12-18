"""Prefect flow orchestrating daily news scraping, Kafka event streaming, Polars processing, and DB sync.

Scheduled twice daily at 10:00 and 17:00 (Europe/Madrid):
1. Runs ``news_scraper.run_once`` (all visible days on initial run, today-only thereafter).
2. Publishes scraped (and pending uncleaned) raw ``.md`` files to Kafka topic ``raw.articles``.
3. Runs bounded Kafka consumption on ``raw.articles`` -> Markdown cleaning -> ``cleaned.articles``
   and validates DLQ/error thresholds before continuing.
4. Consumes ``cleaned.articles`` in a bounded batch to verify the cleaned corpus from Kafka.
5. Transforms, normalizes, deduplicates, and aggregates the cleaned corpus with Polars
   (``polars_pipeline.run_polars_pipeline``), exporting ``articles.parquet`` and ``polars_summary.json``.
6. Persists structured records to PostgreSQL and indexes embeddings into Elasticsearch.
7. Publishes an execution summary artifact in Prefect.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from prefect import flow, get_run_logger, task
from prefect.schedules import Cron

try:
    from prefect.artifacts import create_markdown_artifact
except ImportError:  # pragma: no cover - older/stub Prefect environments
    create_markdown_artifact = None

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
from pipeline.streaming.consumers.article_cleaner_consumer import consume_and_clean
from pipeline.streaming.consumers.cleaned_article_consumer import consume_cleaned_articles
from pipeline.streaming.producers.raw_article_producer import publish_raw_articles
from storage.elastic.sync import sync_parquet_to_elasticsearch
from storage.postgres.db import sync_parquet_to_postgres

_HOOK_LOGGER = logging.getLogger("egia.prefect.hooks")


def _on_failure_hook(flow_or_task: Any, run_obj: Any, state: Any) -> None:
    """Log structured failure details when a Prefect flow or task fails."""
    name = getattr(flow_or_task, "name", repr(flow_or_task))
    run_id = getattr(run_obj, "id", "unknown")
    message = getattr(state, "message", "")
    _HOOK_LOGGER.error(
        "Prefect failure hook: target=%s run_id=%s state=%s message=%s",
        name,
        run_id,
        getattr(state, "name", "Failed"),
        message,
    )


def _on_completion_hook(flow_or_task: Any, run_obj: Any, state: Any) -> None:
    """Log structured completion details when the Prefect flow finishes."""
    name = getattr(flow_or_task, "name", repr(flow_or_task))
    run_id = getattr(run_obj, "id", "unknown")
    _HOOK_LOGGER.info(
        "Prefect completion hook: target=%s run_id=%s state=%s",
        name,
        run_id,
        getattr(state, "name", "Completed"),
    )


def _generate_flow_run_name() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"egia-ingesta-{stamp}"


@task(
    name="scrape-news",
    retries=2,
    retry_delay_seconds=[15, 30],
    timeout_seconds=1800,
    on_failure=[_on_failure_hook],
)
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


@task(
    name="publish-raw-articles-kafka",
    retries=2,
    retry_delay_seconds=[10, 20],
    timeout_seconds=300,
    on_failure=[_on_failure_hook],
)
def publish_raw_articles_task(
    written_md_files: list[str],
    *,
    input_dir: Path = DEFAULT_SCRAPE_DIR,
    cleaned_dir: Path = DEFAULT_CLEANED_DIR,
    include_uncleaned: bool = True,
    bootstrap_servers: str | None = None,
) -> dict[str, Any]:
    """Publish scraped (and optionally pending uncleaned) ``.md`` files to ``raw.articles``."""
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
        "Kafka raw publish complete: queued=%s published=%s errors=%s",
        res["queued"],
        res["published"],
        res.get("errors_count", 0),
    )
    if res.get("errors_count", 0) > 0:
        raise RuntimeError(
            f"Kafka raw publish reported {res['errors_count']} error(s): {res.get('errors', [])[:3]}"
        )
    return res


@task(
    name="consume-raw-and-clean-kafka",
    retries=2,
    retry_delay_seconds=[10, 30],
    timeout_seconds=900,
    on_failure=[_on_failure_hook],
)
def consume_raw_and_clean_kafka_task(
    *,
    input_dir: Path = DEFAULT_SCRAPE_DIR,
    output_dir: Path = DEFAULT_CLEANED_DIR,
    bootstrap_servers: str | None = None,
    min_words: int = 25,
    max_messages: int | None = None,
    idle_exit_seconds: float = 15.0,
    max_dlq_ratio: float = 0.25,
) -> dict[str, Any]:
    """Consume ``raw.articles`` in a bounded batch, clean Markdown, and emit ``cleaned.articles``."""
    logger = get_run_logger()
    summary = consume_and_clean(
        input_dir=input_dir,
        output_dir=output_dir,
        bootstrap_servers=bootstrap_servers,
        min_words=min_words,
        max_messages=max_messages,
        idle_exit_seconds=idle_exit_seconds,
    )
    consumed = int(summary.get("consumed", 0))
    dlq_sent = int(summary.get("dlq_sent", 0))
    errors = int(summary.get("errors", 0))
    dlq_ratio = (dlq_sent / consumed) if consumed > 0 else 0.0
    logger.info(
        "Kafka raw->cleaned complete: consumed=%s cleaned_ok=%s skipped=%s dlq=%s errors=%s",
        consumed,
        summary.get("cleaned_ok", 0),
        summary.get("skipped", 0),
        dlq_sent,
        errors,
    )
    if errors > 0:
        raise RuntimeError(
            f"Kafka cleaner consumer finished with {errors} uncommitted delivery/processing error(s)."
        )
    if consumed > 0 and dlq_ratio > max_dlq_ratio:
        raise RuntimeError(
            f"DLQ ratio {dlq_ratio:.1%} ({dlq_sent}/{consumed}) exceeded threshold {max_dlq_ratio:.1%}."
        )
    return summary


@task(
    name="consume-cleaned-articles-kafka",
    retries=2,
    retry_delay_seconds=[10, 20],
    timeout_seconds=300,
    on_failure=[_on_failure_hook],
)
def consume_cleaned_articles_task(
    *,
    cleaned_dir: Path = DEFAULT_CLEANED_DIR,
    bootstrap_servers: str | None = None,
    max_messages: int | None = None,
    idle_exit_seconds: float = 10.0,
) -> dict[str, Any]:
    """Consume ``cleaned.articles`` in a bounded batch and verify cleaned files before Polars."""
    logger = get_run_logger()
    summary = consume_cleaned_articles(
        cleaned_dir=cleaned_dir,
        bootstrap_servers=bootstrap_servers,
        max_messages=max_messages,
        idle_exit_seconds=idle_exit_seconds,
    )
    logger.info(
        "Kafka cleaned.articles consumption complete: consumed=%s valid=%s missing=%s errors=%s",
        summary["consumed"],
        summary["valid_articles"],
        summary["missing_files"],
        summary["errors"],
    )
    if summary.get("errors", 0) > 0:
        raise RuntimeError(
            f"cleaned.articles consumer encountered {summary['errors']} error(s)."
        )
    return summary


@task(
    name="clean-markdown-offline-fallback",
    retries=1,
    retry_delay_seconds=10,
    timeout_seconds=600,
    on_failure=[_on_failure_hook],
)
def offline_clean_markdown_task(
    *,
    input_dir: Path = DEFAULT_SCRAPE_DIR,
    output_dir: Path = DEFAULT_CLEANED_DIR,
    min_words: int = 25,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Direct Markdown cleaning used only when Kafka orchestration is explicitly disabled."""
    logger = get_run_logger()
    summary = run_cleaning(
        input_dir=input_dir,
        output_dir=output_dir,
        min_words=min_words,
        overwrite=overwrite,
    )
    logger.info(
        "Offline Markdown cleaning complete: processed=%s skipped_existing=%s skipped_dup=%s skipped_non_ed=%s",
        summary["processed"],
        summary["skipped_existing"],
        summary["skipped_duplicate"],
        summary["skipped_non_editorial"],
    )
    return summary


@task(
    name="transform-articles-polars",
    retries=1,
    retry_delay_seconds=10,
    timeout_seconds=600,
    on_failure=[_on_failure_hook],
)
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


@task(
    name="persist-articles-postgres",
    retries=2,
    retry_delay_seconds=[15, 30],
    timeout_seconds=600,
    on_failure=[_on_failure_hook],
)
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


@task(
    name="index-embeddings-elasticsearch",
    retries=2,
    retry_delay_seconds=[15, 30],
    timeout_seconds=1800,
    on_failure=[_on_failure_hook],
)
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


@task(name="publish-run-summary-artifact")
def publish_run_summary_task(run_summary: dict[str, Any]) -> str:
    """Publish a structured Markdown summary artifact to Prefect for observability."""
    logger = get_run_logger()
    scrape = run_summary.get("scrape", {})
    kafka_raw = run_summary.get("kafka_raw", {})
    kafka_clean = run_summary.get("kafka_cleaner", {})
    kafka_cleaned = run_summary.get("kafka_cleaned_consumer", {})
    polars = run_summary.get("polars", {})
    pg = run_summary.get("postgres", {})
    es = run_summary.get("elasticsearch", {})

    markdown = "\n".join(
        [
            "# Resumen de ejecución · Pipeline egIA",
            "",
            "| Etapa | Métricas clave |",
            "|---|---|",
            f"| Scraping (Firecrawl) | guardados={scrape.get('saved_ok', 0)}, dup={scrape.get('skipped_duplicate', 0)}, errores={scrape.get('scrape_errors_count', 0)} |",
            f"| Kafka `raw.articles` (productor) | encolados={kafka_raw.get('queued', 0)}, publicados={kafka_raw.get('published', 0)}, errores={kafka_raw.get('errors_count', 0)} |",
            f"| Kafka cleaner (`raw` -> `cleaned`) | consumidos={kafka_clean.get('consumed', 0)}, limpios={kafka_clean.get('cleaned_ok', 0)}, dlq={kafka_clean.get('dlq_sent', 0)}, errores={kafka_clean.get('errors', 0)} |",
            f"| Kafka `cleaned.articles` (consumidor) | consumidos={kafka_cleaned.get('consumed', 0)}, válidos={kafka_cleaned.get('valid_articles', 0)}, faltantes={kafka_cleaned.get('missing_files', 0)} |",
            f"| Polars | entrada={polars.get('input_rows', 0)}, filtrados={polars.get('filtered_non_editorial_or_short', 0)}, dedup={polars.get('deduplicated_rows', 0)}, salida={polars.get('output_rows', 0)} |",
            f"| PostgreSQL | upserted={pg.get('upserted_articles', 'skipped')}, duración_ms={pg.get('duration_ms', '-')} |",
            f"| Elasticsearch | nuevos={es.get('new_articles_processed', 'skipped')}, chunks={es.get('indexed_chunks', '-')} |",
        ]
    )
    if create_markdown_artifact is not None:
        try:
            create_markdown_artifact(
                key="egia-pipeline-run-summary",
                markdown=markdown,
                description="Resumen de ejecución del pipeline diario de egIA",
            )
        except Exception as exc:
            logger.warning("Could not publish Prefect Markdown artifact: %s", exc)
    logger.info("Pipeline run summary ready (%d chars)", len(markdown))
    return markdown


@flow(
    name="egia-daily-news-pipeline",
    flow_run_name=_generate_flow_run_name,
    on_failure=[_on_failure_hook],
    on_completion=[_on_completion_hook],
)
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
    use_kafka: bool = True,
    max_kafka_messages: int | None = 5000,
    kafka_idle_timeout_seconds: float = 15.0,
    max_dlq_ratio: float = 0.25,
) -> dict[str, Any]:
    """End-to-end Prefect flow with explicit dependencies:

    scrape -> raw.articles -> bounded cleaner -> cleaned.articles -> Polars -> PostgreSQL + Elasticsearch.
    """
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

    if use_kafka:
        kafka_raw_summary = publish_raw_articles_task(
            written_files,
            bootstrap_servers=bootstrap_servers,
        )
        cleaner_summary = consume_raw_and_clean_kafka_task(
            bootstrap_servers=bootstrap_servers,
            min_words=min_words,
            max_messages=max_kafka_messages,
            idle_exit_seconds=kafka_idle_timeout_seconds,
            max_dlq_ratio=max_dlq_ratio,
            wait_for=[kafka_raw_summary],
        )
        cleaned_consumer_summary = consume_cleaned_articles_task(
            bootstrap_servers=bootstrap_servers,
            max_messages=max_kafka_messages,
            idle_exit_seconds=min(kafka_idle_timeout_seconds, 10.0),
            wait_for=[cleaner_summary],
        )
        polars_wait = [cleaned_consumer_summary]
    else:
        kafka_raw_summary = {"skipped": True, "reason": "use_kafka=False"}
        cleaner_summary = offline_clean_markdown_task(
            min_words=min_words,
            overwrite=overwrite_cleaned,
        )
        cleaned_consumer_summary = {"skipped": True, "reason": "use_kafka=False"}
        polars_wait = [cleaner_summary]

    polars_summary = transform_articles_polars_task(
        include_seed_data=include_seed_data,
        selected_media=media_filter,
        min_words=min_words,
        wait_for=polars_wait,
    )

    parquet_path = Path(polars_summary["output_parquet"])
    summary_path = Path(polars_summary["output_summary"])

    if persist_to_postgres:
        postgres_summary = persist_articles_postgres_task(
            parquet_path=parquet_path,
            summary_path=summary_path,
            init_schema=True,
            wait_for=[polars_summary],
        )
    else:
        postgres_summary = {"skipped": True}

    if index_to_elasticsearch:
        es_summary = index_embeddings_elasticsearch_task(
            parquet_path=parquet_path,
            wait_for=[polars_summary],
        )
    else:
        es_summary = {"skipped": True}

    result: dict[str, Any] = {
        "scrape": {
            "initial_run": scrape_summary["initial_run"],
            "today_only": scrape_summary["today_only"],
            "saved_ok": scrape_summary["saved_ok"],
            "skipped_old_date": scrape_summary["skipped_old_date"],
            "skipped_duplicate": scrape_summary["skipped_duplicate"],
            "scrape_errors_count": scrape_summary["scrape_errors_count"],
        },
        "kafka_raw": kafka_raw_summary,
        "kafka_cleaner": cleaner_summary,
        "kafka_cleaned_consumer": cleaned_consumer_summary,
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
    publish_run_summary_task(result)
    return result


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
        "--skip-kafka",
        action="store_true",
        help="Run direct offline cleaning instead of Kafka raw->cleaned orchestration.",
    )
    parser.add_argument("--max-kafka-messages", type=int, default=5000)
    parser.add_argument("--kafka-idle-timeout", type=float, default=15.0)
    parser.add_argument("--max-dlq-ratio", type=float, default=0.25)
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
        use_kafka=not args.skip_kafka,
        max_kafka_messages=args.max_kafka_messages,
        kafka_idle_timeout_seconds=args.kafka_idle_timeout,
        max_dlq_ratio=args.max_dlq_ratio,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
