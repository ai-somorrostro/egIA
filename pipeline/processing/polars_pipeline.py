"""Polars-based tabular transformation and aggregation pipeline for egIA articles.

Reads RAG-cleaned Markdown articles from ``ingest/files/cleaned/`` (and optionally
the read-only seed Markdown files under ``data/<media>/``), normalizes heterogeneous
metadata and timestamps into a typed Polars ``DataFrame`` / ``LazyFrame``, filters
non-editorial or short items, deduplicates by ``article_id`` and ``(media, title)``,
computes content/quality metrics and aggregations, and writes a structured Parquet
dataset + JSON summary under ``ingest/files/processed/``.

This module runs downstream of ``clean_markdown.py`` and never modifies raw or
cleaned ``.md`` files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import polars as pl

from ingest.sources.media_registry import (
    _extract_section,
    canonicalize_url,
    get_media_config,
    infer_topic,
)
from pipeline.processing.clean_markdown import (
    DEFAULT_OUTPUT_DIR as DEFAULT_CLEANED_DIR,
    _split_frontmatter,
    clean_markdown_body,
)
from pipeline.processing.quality import QualityThresholds, build_quality_report

logger = logging.getLogger("egia.polars")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SEED_DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_PROCESSED_DIR = PROJECT_ROOT / "ingest" / "files" / "processed"
DEFAULT_PARQUET_FILENAME = "articles.parquet"
DEFAULT_SUMMARY_FILENAME = "polars_summary.json"

_IGNORED_SEED_DIRS = frozenset({"__pycache__"})

RAW_ARTICLES_SCHEMA: dict[str, pl.DataType] = {
    "article_id": pl.String,
    "media": pl.String,
    "topic": pl.String,
    "section": pl.String,
    "title": pl.String,
    "description": pl.String,
    "url": pl.String,
    "authors": pl.List(pl.String),
    "tags": pl.List(pl.String),
    "source_global_urls": pl.List(pl.String),
    "published_at_raw": pl.String,
    "modified_at_raw": pl.String,
    "scraped_at_raw": pl.String,
    "cleaned_at_raw": pl.String,
    "language": pl.String,
    "image_url": pl.String,
    "source_origin": pl.String,
    "source_path": pl.String,
    "body": pl.String,
}


def _coerce_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _coerce_iso_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    return text or None


def _coerce_str_list(value: Any, *, strip_wikilinks: bool = False) -> list[str]:
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    out: list[str] = []
    for item in items:
        if item is None:
            continue
        text = str(item).strip()
        if strip_wikilinks:
            text = re.sub(r"^\[\[|\]\]$", "", text).strip()
        if text:
            out.append(text)
    return out


def _record_from_cleaned_file(path: Path) -> dict[str, Any] | None:
    """Parse one RAG-cleaned Markdown file into a normalized raw record."""
    raw_text = path.read_text(encoding="utf-8")
    meta, body = _split_frontmatter(raw_text)
    if not meta:
        return None

    raw_url = _coerce_str(meta.get("url")) or ""
    canonical_url = canonicalize_url(raw_url) if raw_url else ""
    if canonical_url and "#" in raw_url:
        frag = raw_url.split("#", 1)[1].strip()
        if frag.startswith("entry-"):
            canonical_url = f"{canonical_url}#{frag}"
    article_id = _coerce_str(meta.get("article_id")) or (
        hashlib.sha256(canonical_url.encode("utf-8")).hexdigest()[:16] if canonical_url else ""
    )
    return {
        "article_id": article_id,
        "media": _coerce_str(meta.get("media")) or path.parent.parent.name,
        "topic": _coerce_str(meta.get("topic")) or "actualidad",
        "section": _coerce_str(meta.get("section")),
        "title": _coerce_str(meta.get("title")) or "",
        "description": _coerce_str(meta.get("description")),
        "url": canonical_url,
        "authors": _coerce_str_list(meta.get("author")),
        "tags": _coerce_str_list(meta.get("tags")),
        "source_global_urls": _coerce_str_list(meta.get("source_global_urls")),
        "published_at_raw": _coerce_iso_str(meta.get("published_at")),
        "modified_at_raw": _coerce_iso_str(meta.get("modified_at")),
        "scraped_at_raw": _coerce_iso_str(meta.get("scraped_at")),
        "cleaned_at_raw": _coerce_iso_str(meta.get("cleaned_at")),
        "language": _coerce_str(meta.get("language")) or "es",
        "image_url": _coerce_str(meta.get("image_url")),
        "source_origin": "scraped",
        "source_path": str(path),
        "body": body.strip(),
    }


def _record_from_seed_file(path: Path) -> dict[str, Any] | None:
    """Parse one read-only seed Markdown file from ``data/<media>/`` without altering it."""
    raw_text = path.read_text(encoding="utf-8")
    meta, raw_body = _split_frontmatter(raw_text)
    if not meta:
        return None

    media = path.parent.name
    raw_url = _coerce_str(meta.get("source")) or _coerce_str(meta.get("url")) or ""
    canonical_url = canonicalize_url(raw_url) if raw_url else ""
    title = _coerce_str(meta.get("title")) or ""
    article_id = (
        hashlib.sha256(canonical_url.encode("utf-8")).hexdigest()[:16]
        if canonical_url
        else hashlib.sha256(f"{media}::{title}".encode("utf-8")).hexdigest()[:16]
    )

    cleaned_body = clean_markdown_body(raw_body, media=media, title=title).strip()
    tags = [t for t in _coerce_str_list(meta.get("tags")) if t.lower() != "clippings"]
    section = _extract_section(meta, canonical_url, media, []) if canonical_url else None
    topic = infer_topic(section, canonical_url, [], tags) if canonical_url else "actualidad"
    cfg = get_media_config(canonical_url) if canonical_url else None

    return {
        "article_id": article_id,
        "media": media,
        "topic": topic,
        "section": section,
        "title": title,
        "description": _coerce_str(meta.get("description")),
        "url": canonical_url,
        "authors": _coerce_str_list(meta.get("author"), strip_wikilinks=True),
        "tags": tags,
        "source_global_urls": [],
        "published_at_raw": _coerce_iso_str(meta.get("published") or meta.get("published_at")),
        "modified_at_raw": None,
        "scraped_at_raw": _coerce_iso_str(meta.get("created") or meta.get("scraped_at")),
        "cleaned_at_raw": None,
        "language": cfg.default_language if cfg else "es",
        "image_url": None,
        "source_origin": "seed_data",
        "source_path": str(path),
        "body": cleaned_body,
    }


def _discover_seed_files(seed_data_dir: Path, selected_media: set[str] | None = None) -> list[Path]:
    files: list[Path] = []
    if not seed_data_dir.exists():
        return files
    for child in sorted(seed_data_dir.iterdir()):
        if not child.is_dir() or child.name in _IGNORED_SEED_DIRS:
            continue
        if selected_media and child.name not in selected_media:
            continue
        files.extend(sorted(child.rglob("*.md")))
    return files


def _discover_cleaned_files(cleaned_dir: Path, selected_media: set[str] | None = None) -> list[Path]:
    files: list[Path] = []
    if not cleaned_dir.exists():
        return files
    for child in sorted(cleaned_dir.iterdir()):
        if not child.is_dir():
            continue
        if selected_media and child.name not in selected_media:
            continue
        files.extend(sorted(child.rglob("*.md")))
    return files


def records_to_dataframe(records: list[dict[str, Any]]) -> pl.DataFrame:
    """Convert raw article dictionaries into a strictly typed Polars ``DataFrame``."""
    if not records:
        return pl.DataFrame(schema=RAW_ARTICLES_SCHEMA)
    return pl.DataFrame(records, schema=RAW_ARTICLES_SCHEMA)


def load_articles_dataframe(
    cleaned_dir: Path = DEFAULT_CLEANED_DIR,
    *,
    seed_data_dir: Path | None = DEFAULT_SEED_DATA_DIR,
    include_seed_data: bool = True,
    selected_media: set[str] | None = None,
) -> pl.DataFrame:
    """Extract cleaned (and optional seed) Markdown articles into a Polars ``DataFrame``."""
    records: list[dict[str, Any]] = []

    for path in _discover_cleaned_files(cleaned_dir, selected_media=selected_media):
        rec = _record_from_cleaned_file(path)
        if rec is not None:
            records.append(rec)

    if include_seed_data and seed_data_dir is not None:
        for path in _discover_seed_files(seed_data_dir, selected_media=selected_media):
            rec = _record_from_seed_file(path)
            if rec is not None:
                records.append(rec)

    return records_to_dataframe(records)


def _clean_nullable_str(col_name: str) -> pl.Expr:
    cleaned = pl.col(col_name).str.strip_chars()
    return pl.when(cleaned == "").then(None).otherwise(cleaned)


def _parse_timestamp_utc(col_name: str, naive_tz: str = "Europe/Madrid") -> pl.Expr:
    """Parse heterogeneous ISO timestamps and date-only strings into UTC ``Datetime``."""
    cleaned = _clean_nullable_str(col_name).str.replace(r"Z$", "+00:00")
    with_tz = (
        cleaned.str.to_datetime("%Y-%m-%dT%H:%M:%S%.f%:z", strict=False)
        .dt.convert_time_zone("UTC")
    )
    naive_dt = (
        cleaned.str.to_datetime("%Y-%m-%dT%H:%M:%S%.f", strict=False)
        .dt.replace_time_zone(naive_tz)
        .dt.convert_time_zone("UTC")
    )
    date_only = (
        cleaned.str.to_datetime("%Y-%m-%d", strict=False)
        .dt.replace_time_zone(naive_tz)
        .dt.convert_time_zone("UTC")
    )
    return pl.coalesce([with_tz, naive_dt, date_only])


def _clean_str_list_expr(col_name: str) -> pl.Expr:
    return (
        pl.col(col_name)
        .list.eval(pl.element().str.strip_chars())
        .list.eval(pl.element().filter(pl.element() != ""))
    )


def _normalize_and_enrich_lf(lf: pl.LazyFrame, *, local_tz: str = "Europe/Madrid") -> pl.LazyFrame:
    """Normalize text/list/timestamp fields and compute derived metrics in Polars."""
    return lf.with_columns(
        _clean_nullable_str("article_id").alias("article_id"),
        _clean_nullable_str("media").str.to_lowercase().alias("media"),
        _clean_nullable_str("topic").str.to_lowercase().fill_null("actualidad").alias("topic"),
        _clean_nullable_str("section").alias("section"),
        _clean_nullable_str("title").alias("title"),
        _clean_nullable_str("description").alias("description"),
        _clean_nullable_str("url").alias("url"),
        _clean_str_list_expr("authors").alias("authors"),
        _clean_str_list_expr("tags").alias("tags"),
        _clean_str_list_expr("source_global_urls").alias("source_global_urls"),
        _clean_nullable_str("language").str.to_lowercase().fill_null("es").alias("language"),
        _clean_nullable_str("image_url").alias("image_url"),
        _parse_timestamp_utc("published_at_raw", naive_tz=local_tz).alias("published_at_utc"),
        _parse_timestamp_utc("modified_at_raw", naive_tz=local_tz).alias("modified_at_utc"),
        _parse_timestamp_utc("scraped_at_raw", naive_tz=local_tz).alias("scraped_at_utc"),
        _parse_timestamp_utc("cleaned_at_raw", naive_tz=local_tz).alias("cleaned_at_utc"),
        pl.col("body").str.strip_chars().alias("body"),
    ).with_columns(
        pl.col("published_at_utc")
        .dt.convert_time_zone(local_tz)
        .dt.date()
        .alias("published_date"),
        pl.col("published_at_utc")
        .dt.convert_time_zone(local_tz)
        .dt.year()
        .cast(pl.Int32)
        .alias("published_year"),
        pl.col("published_at_utc")
        .dt.convert_time_zone(local_tz)
        .dt.month()
        .cast(pl.Int8)
        .alias("published_month"),
        pl.col("body").str.extract_all(r"\b\w+\b").list.len().cast(pl.Int64).alias("word_count"),
        pl.col("body").str.len_chars().cast(pl.Int64).alias("char_count"),
        pl.when(pl.col("body") == "")
        .then(pl.lit(0, dtype=pl.Int64))
        .otherwise(pl.col("body").str.split("\n\n").list.len().cast(pl.Int64))
        .alias("paragraph_count"),
        pl.col("authors").list.len().cast(pl.Int32).alias("author_count"),
        pl.col("tags").list.len().cast(pl.Int32).alias("tag_count"),
        (pl.col("authors").list.len() > 0).alias("has_author"),
        (pl.col("tags").list.len() > 0).alias("has_tags"),
        pl.col("title")
        .str.to_lowercase()
        .str.replace_all(r"[^a-z0-9áéíóúüñ]+", " ")
        .str.strip_chars()
        .alias("title_norm"),
        pl.when(pl.col("source_origin") == "scraped")
        .then(pl.lit(0, dtype=pl.Int8))
        .otherwise(pl.lit(1, dtype=pl.Int8))
        .alias("_origin_priority"),
    )


def _filter_editorial_lf(lf: pl.LazyFrame, *, min_words: int = 25) -> pl.LazyFrame:
    """Filter out missing keys, legal/404 pages, and articles below ``min_words``."""
    base_filter = (
        pl.col("article_id").is_not_null()
        & pl.col("media").is_not_null()
        & pl.col("title").is_not_null()
        & pl.col("url").is_not_null()
        & (
            ~pl.col("title")
            .str.to_lowercase()
            .str.contains(
                r"^(?:404\s+not\s+found|aviso\s+legal|pol[íi]tica\s+de\s+(?:privacidad|cookies)|ciudadano20\b)"
            )
        )
        & (
            ~pl.col("url")
            .str.to_lowercase()
            .str.contains(
                r"(?:aviso-legal|politica-de-privacidad|politica-de-cookies|condiciones-generales)"
            )
        )
    )
    if min_words > 0:
        base_filter = base_filter & (pl.col("word_count") >= min_words)
    return lf.filter(base_filter)


def _deduplicate_articles_lf(lf: pl.LazyFrame) -> pl.LazyFrame:
    """Deterministically deduplicate by ``article_id`` and ``(media, title_norm)``."""
    return (
        lf.sort(
            by=["_origin_priority", "cleaned_at_utc", "scraped_at_utc", "word_count"],
            descending=[False, True, True, True],
            nulls_last=True,
        )
        .unique(subset=["article_id"], keep="first", maintain_order=True)
        .unique(subset=["url"], keep="first", maintain_order=True)
        .unique(subset=["media", "title_norm"], keep="first", maintain_order=True)
        .drop(
            [
                "_origin_priority",
                "title_norm",
                "published_at_raw",
                "modified_at_raw",
                "scraped_at_raw",
                "cleaned_at_raw",
            ]
        )
    )


def transform_articles_lf(
    lf: pl.LazyFrame,
    *,
    min_words: int = 25,
    local_tz: str = "Europe/Madrid",
) -> pl.LazyFrame:
    """Apply Polars normalization, enrichment, quality filtering, and deduplication."""
    enriched = _normalize_and_enrich_lf(lf, local_tz=local_tz)
    filtered = _filter_editorial_lf(enriched, min_words=min_words)
    return _deduplicate_articles_lf(filtered)


def transform_articles_df(
    df: pl.DataFrame,
    *,
    min_words: int = 25,
    local_tz: str = "Europe/Madrid",
) -> tuple[pl.DataFrame, dict[str, int]]:
    """Execute the Polars transformation plan and return ``(transformed_df, metrics)``."""
    input_rows = df.height
    if input_rows == 0:
        empty = transform_articles_lf(df.lazy(), min_words=min_words, local_tz=local_tz).collect()
        return empty, {
            "input_rows": 0,
            "filtered_non_editorial_or_short": 0,
            "deduplicated_rows": 0,
            "output_rows": 0,
        }

    filtered_df = _filter_editorial_lf(
        _normalize_and_enrich_lf(df.lazy(), local_tz=local_tz),
        min_words=min_words,
    ).collect()
    pre_dedup_rows = filtered_df.height
    transformed = _deduplicate_articles_lf(filtered_df.lazy()).collect()
    output_rows = transformed.height

    return transformed, {
        "input_rows": input_rows,
        "filtered_non_editorial_or_short": max(0, input_rows - pre_dedup_rows),
        "deduplicated_rows": max(0, pre_dedup_rows - output_rows),
        "output_rows": output_rows,
    }


def summarize_articles_df(df: pl.DataFrame) -> dict[str, Any]:
    """Compute dataset-level aggregations using Polars ``group_by`` expressions."""
    if df.height == 0:
        return {
            "total_articles": 0,
            "total_words": 0,
            "avg_word_count": 0.0,
            "null_published_at_count": 0,
            "by_media": {},
            "by_topic": {},
            "by_source_origin": {},
            "recent_published_dates": {},
        }

    totals = df.select(
        pl.len().alias("total_articles"),
        pl.col("word_count").sum().alias("total_words"),
        pl.col("word_count").mean().round(2).alias("avg_word_count"),
        pl.col("published_at_utc").is_null().sum().alias("null_published_at_count"),
    ).to_dicts()[0]

    by_media_rows = (
        df.group_by("media")
        .agg(
            pl.len().alias("articles"),
            pl.col("word_count").mean().round(1).alias("avg_words"),
        )
        .sort("media")
        .to_dicts()
    )
    by_topic_rows = (
        df.group_by("topic")
        .agg(pl.len().alias("articles"))
        .sort("articles", descending=True)
        .to_dicts()
    )
    by_origin_rows = (
        df.group_by("source_origin")
        .agg(pl.len().alias("articles"))
        .sort("source_origin")
        .to_dicts()
    )
    recent_date_rows = (
        df.filter(pl.col("published_date").is_not_null())
        .group_by("published_date")
        .agg(pl.len().alias("articles"))
        .sort("published_date", descending=True)
        .head(15)
        .to_dicts()
    )

    return {
        "total_articles": int(totals["total_articles"]),
        "total_words": int(totals["total_words"] or 0),
        "avg_word_count": float(totals["avg_word_count"] or 0.0),
        "null_published_at_count": int(totals["null_published_at_count"]),
        "by_media": {
            r["media"]: {"articles": int(r["articles"]), "avg_words": float(r["avg_words"] or 0.0)}
            for r in by_media_rows
        },
        "by_topic": {r["topic"]: int(r["articles"]) for r in by_topic_rows},
        "by_source_origin": {r["source_origin"]: int(r["articles"]) for r in by_origin_rows},
        "recent_published_dates": {
            r["published_date"].isoformat(): int(r["articles"]) for r in recent_date_rows
        },
    }


def run_polars_pipeline(
    *,
    cleaned_dir: Path = DEFAULT_CLEANED_DIR,
    seed_data_dir: Path | None = DEFAULT_SEED_DATA_DIR,
    include_seed_data: bool = True,
    output_dir: Path = DEFAULT_PROCESSED_DIR,
    parquet_filename: str = DEFAULT_PARQUET_FILENAME,
    summary_filename: str = DEFAULT_SUMMARY_FILENAME,
    selected_media: set[str] | None = None,
    min_words: int = 25,
    local_tz: str = "Europe/Madrid",
    dry_run: bool = False,
    quality_thresholds: QualityThresholds | None = None,
    fail_on_quality_error: bool = False,
) -> dict[str, Any]:
    """Run the end-to-end Polars extraction, quality validation, and Parquet export pipeline."""
    started = time.perf_counter()
    raw_df = load_articles_dataframe(
        cleaned_dir,
        seed_data_dir=seed_data_dir,
        include_seed_data=include_seed_data,
        selected_media=selected_media,
    )
    if raw_df.height == 0:
        enriched_df = _normalize_and_enrich_lf(raw_df.lazy(), local_tz=local_tz).collect()
        pre_dedup_df = _filter_editorial_lf(enriched_df.lazy(), min_words=min_words).collect()
        transformed_df = _deduplicate_articles_lf(pre_dedup_df.lazy()).collect()
    else:
        enriched_df = _normalize_and_enrich_lf(raw_df.lazy(), local_tz=local_tz).collect()
        pre_dedup_df = _filter_editorial_lf(enriched_df.lazy(), min_words=min_words).collect()
        transformed_df = _deduplicate_articles_lf(pre_dedup_df.lazy()).collect()

    transform_metrics = {
        "input_rows": raw_df.height,
        "filtered_non_editorial_or_short": max(0, raw_df.height - pre_dedup_df.height),
        "deduplicated_rows": max(0, pre_dedup_df.height - transformed_df.height),
        "output_rows": transformed_df.height,
    }
    quality_report = build_quality_report(
        raw_df=raw_df,
        enriched_pre_filter_df=enriched_df,
        pre_dedup_df=pre_dedup_df,
        transformed_df=transformed_df,
        min_words=min_words,
        thresholds=quality_thresholds,
    )
    aggregations = summarize_articles_df(transformed_df)
    duration_ms = int((time.perf_counter() - started) * 1000)

    ran_at = datetime.now(timezone.utc)
    parquet_path = output_dir / parquet_filename
    summary_path = output_dir / summary_filename
    quality_run_path = output_dir / "quality_runs" / f"quality_{ran_at.strftime('%Y%m%dT%H%M%SZ')}.json"

    result: dict[str, Any] = {
        "ran_at_utc": ran_at.isoformat(),
        "dry_run": dry_run,
        "processing_duration_ms": duration_ms,
        "cleaned_dir": str(cleaned_dir),
        "seed_data_dir": str(seed_data_dir) if include_seed_data and seed_data_dir else None,
        "output_parquet": str(parquet_path),
        "output_summary": str(summary_path),
        "output_quality_run": str(quality_run_path) if not dry_run else None,
        "schema": {col: str(dtype) for col, dtype in transformed_df.schema.items()},
        **transform_metrics,
        **aggregations,
        "quality_report": quality_report,
    }

    if quality_report["status"] == "warning":
        logger.warning("Polars quality warnings: %s", quality_report["warnings"])
    elif quality_report["status"] == "fail":
        logger.error("Polars quality check FAILED: %s", quality_report["failures"])
    else:
        logger.info(
            "Polars quality OK: in=%d out=%d dup_removed=%d duration_ms=%d",
            transform_metrics["input_rows"],
            transform_metrics["output_rows"],
            transform_metrics["deduplicated_rows"],
            duration_ms,
        )

    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
        tmp_parquet = parquet_path.with_suffix(".parquet.tmp")
        transformed_df.write_parquet(tmp_parquet, compression="zstd")
        tmp_parquet.replace(parquet_path)

        tmp_summary = summary_path.with_suffix(".json.tmp")
        tmp_summary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_summary.replace(summary_path)

        quality_run_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_quality = quality_run_path.with_suffix(".json.tmp")
        tmp_quality.write_text(
            json.dumps(
                {
                    "ran_at_utc": result["ran_at_utc"],
                    "processing_duration_ms": duration_ms,
                    **quality_report,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        tmp_quality.replace(quality_run_path)

    if fail_on_quality_error and quality_report["status"] == "fail":
        raise ValueError(f"Polars quality validation failed: {quality_report['failures']}")

    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the egIA Polars transformation pipeline over cleaned Markdown articles."
    )
    parser.add_argument("--cleaned-dir", type=Path, default=DEFAULT_CLEANED_DIR)
    parser.add_argument("--seed-dir", type=Path, default=DEFAULT_SEED_DATA_DIR)
    parser.add_argument(
        "--no-seed",
        action="store_true",
        help="Exclude read-only seed Markdown files under data/<media>/.",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    parser.add_argument("--media", nargs="+", help="Optional media keys filter.")
    parser.add_argument("--min-words", type=int, default=25)
    parser.add_argument("--dry-run", action="store_true", help="Compute stats without writing files.")
    parser.add_argument(
        "--strict-quality",
        action="store_true",
        help="Exit non-zero if quality_report status is 'fail'.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    summary = run_polars_pipeline(
        cleaned_dir=args.cleaned_dir,
        seed_data_dir=args.seed_dir,
        include_seed_data=not args.no_seed,
        output_dir=args.output_dir,
        selected_media=set(args.media) if args.media else None,
        min_words=args.min_words,
        dry_run=args.dry_run,
        fail_on_quality_error=args.strict_quality,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
