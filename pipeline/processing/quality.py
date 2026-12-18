"""Polars-based data quality validation and threshold reporting for egIA ingestion runs."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import logging
import re
from typing import Any

import polars as pl

from ingest.sources.media_registry import MEDIA_CONFIGS

logger = logging.getLogger("egia.polars.quality")

_RESIDUAL_HTML_REGEX = r"(?i)</?(?:div|span|script|style|iframe|section|article|p|br|a|img|table|tr|td|ul|li|h[1-6])\b[^>]*>|&nbsp;|&amp;|&quot;"


@dataclass(frozen=True, slots=True)
class QualityThresholds:
    """Configurable warning/failure thresholds for ingestion quality validation."""

    max_null_title_pct: float = 0.0
    max_null_published_at_warn_pct: float = 20.0
    max_null_published_at_fail_pct: float = 65.0
    max_future_dates_warn_pct: float = 1.0
    max_future_dates_fail_pct: float = 10.0
    max_residual_html_warn_pct: float = 2.0
    max_residual_html_fail_pct: float = 15.0
    max_domain_mismatch_warn_pct: float = 5.0
    max_domain_mismatch_fail_pct: float = 25.0
    min_output_rows_when_input_positive: int = 1


def _build_media_domain_patterns() -> dict[str, list[str]]:
    mapping: dict[str, set[str]] = {}
    for cfg in MEDIA_CONFIGS.values():
        base = cfg.domain.lower().removeprefix("www.")
        mapping.setdefault(cfg.key, set()).add(base)
    # EITB uses both orain.eus and eitb.eus across historical/seed URLs
    mapping.setdefault("eitb", set()).update({"orain.eus", "eitb.eus"})
    return {k: sorted(v) for k, v in sorted(mapping.items())}


MEDIA_EXPECTED_DOMAINS: dict[str, list[str]] = _build_media_domain_patterns()

_NULL_CHECK_COLUMNS: tuple[str, ...] = (
    "article_id",
    "media",
    "topic",
    "title",
    "url",
    "published_at_utc",
    "description",
    "body",
    "authors",
    "tags",
)


def compute_null_profile(df: pl.DataFrame) -> dict[str, dict[str, float | int]]:
    """Compute null/empty counts and percentages across core columns using Polars expressions."""
    total = df.height
    if total == 0:
        return {col: {"null_or_empty": 0, "pct": 0.0} for col in _NULL_CHECK_COLUMNS if col in df.columns}

    exprs: list[pl.Expr] = []
    cols_present: list[str] = []
    for col in _NULL_CHECK_COLUMNS:
        if col not in df.columns:
            continue
        cols_present.append(col)
        dtype = df.schema[col]
        if dtype == pl.String:
            expr = (pl.col(col).is_null() | (pl.col(col).str.strip_chars() == "")).sum().alias(col)
        elif isinstance(dtype, pl.List):
            expr = (pl.col(col).is_null() | (pl.col(col).list.len() == 0)).sum().alias(col)
        else:
            expr = pl.col(col).is_null().sum().alias(col)
        exprs.append(expr)

    counts = df.select(exprs).to_dicts()[0] if exprs else {}
    return {
        col: {
            "null_or_empty": int(counts[col]),
            "pct": round((int(counts[col]) / total) * 100.0, 2),
        }
        for col in cols_present
    }


def compute_duplicate_profile(df: pl.DataFrame) -> dict[str, int]:
    """Count duplicate rows by ``article_id``, ``url``, ``(media, title_norm)``, and ``body_hash``."""
    total = df.height
    if total == 0:
        return {
            "total_rows": 0,
            "duplicate_article_id": 0,
            "duplicate_url": 0,
            "duplicate_media_title": 0,
            "duplicate_body_hash": 0,
        }

    normalized_body = (
        pl.col("body")
        .fill_null("")
        .str.to_lowercase()
        .str.replace_all(r"\s+", " ")
        .str.strip_chars()
        .hash()
        .alias("_body_hash")
    )
    probe = df.lazy().with_columns(normalized_body)

    title_col = "title_norm" if "title_norm" in df.columns else "title"
    summary = probe.select(
        (pl.len() - pl.col("article_id").drop_nulls().n_unique()).clip(lower_bound=0).alias("dup_id"),
        (pl.len() - pl.col("url").drop_nulls().n_unique()).clip(lower_bound=0).alias("dup_url"),
        (
            pl.len()
            - pl.struct([pl.col("media"), pl.col(title_col)]).drop_nulls().n_unique()
        )
        .clip(lower_bound=0)
        .alias("dup_media_title"),
        (pl.len() - pl.col("_body_hash").n_unique()).clip(lower_bound=0).alias("dup_body_hash"),
    ).collect().to_dicts()[0]

    return {
        "total_rows": total,
        "duplicate_article_id": int(summary["dup_id"]),
        "duplicate_url": int(summary["dup_url"]),
        "duplicate_media_title": int(summary["dup_media_title"]),
        "duplicate_body_hash": int(summary["dup_body_hash"]),
    }


def compute_discard_breakdown(enriched_df: pl.DataFrame, *, min_words: int = 25) -> dict[str, int]:
    """Classify why input rows were filtered out before deduplication using Polars expressions."""
    if enriched_df.height == 0:
        return {
            "missing_required_keys": 0,
            "non_editorial_title_or_url": 0,
            "below_min_words": 0,
        }

    missing_keys = (
        pl.col("article_id").is_null()
        | pl.col("media").is_null()
        | pl.col("title").is_null()
        | pl.col("url").is_null()
    )
    non_editorial = (
        pl.col("title")
        .fill_null("")
        .str.to_lowercase()
        .str.contains(
            r"^(?:404\s+not\s+found|aviso\s+legal|pol[íi]tica\s+de\s+(?:privacidad|cookies)|ciudadano20\b)"
        )
        | pl.col("url")
        .fill_null("")
        .str.to_lowercase()
        .str.contains(
            r"(?:aviso-legal|politica-de-privacidad|politica-de-cookies|condiciones-generales)"
        )
    )
    below_min = (pl.col("word_count") < min_words) if min_words > 0 else pl.lit(False)

    counts = enriched_df.select(
        missing_keys.sum().alias("missing_required_keys"),
        ((~missing_keys) & non_editorial).sum().alias("non_editorial_title_or_url"),
        ((~missing_keys) & (~non_editorial) & below_min).sum().alias("below_min_words"),
    ).to_dicts()[0]

    return {k: int(v) for k, v in counts.items()}


def _domain_match_expr() -> pl.Expr:
    """Build a vectorized Polars expression verifying ``url`` host matches declared ``media``."""
    host_expr = (
        pl.col("url")
        .fill_null("")
        .str.to_lowercase()
        .str.extract(r"^https?://([^/:?#]+)", 1)
        .str.replace(r"^www\.", "")
    )
    expr = pl.lit(True)
    for media_slug, domains in MEDIA_EXPECTED_DOMAINS.items():
        pattern = r"^(?:.*\.)?(?:" + "|".join(re.escape(d) for d in domains) + r")$"
        matches_expected = host_expr.str.contains(pattern)
        expr = (
            pl.when((pl.col("media") == media_slug) & host_expr.is_not_null() & (host_expr != ""))
            .then(matches_expected)
            .otherwise(expr)
        )
    return expr


def compute_consistency_metrics(
    df: pl.DataFrame,
    *,
    raw_df: pl.DataFrame | None = None,
    min_words: int = 25,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Compute Polars-vectorized consistency checks over transformed articles."""
    current_utc = now_utc or datetime.now(timezone.utc)
    future_cutoff = current_utc + timedelta(hours=1)

    unparseable_dates = 0
    if raw_df is not None and raw_df.height > 0 and "published_at_raw" in raw_df.columns:
        raw_non_null = raw_df.filter(
            pl.col("published_at_raw").is_not_null()
            & (pl.col("published_at_raw").str.strip_chars() != "")
        )
        if raw_non_null.height > 0:
            cleaned = raw_non_null.select(
                pl.col("published_at_raw").str.strip_chars().str.replace(r"Z$", "+00:00").alias("raw")
            )
            parsed = cleaned.select(
                pl.coalesce(
                    [
                        pl.col("raw")
                        .str.to_datetime("%Y-%m-%dT%H:%M:%S%.f%:z", strict=False)
                        .dt.convert_time_zone("UTC"),
                        pl.col("raw")
                        .str.to_datetime("%Y-%m-%dT%H:%M:%S%.f", strict=False)
                        .dt.replace_time_zone("UTC"),
                        pl.col("raw")
                        .str.to_datetime("%Y-%m-%d", strict=False)
                        .dt.replace_time_zone("UTC"),
                    ]
                )
                .is_null()
                .sum()
                .alias("unparseable")
            ).to_dicts()[0]
            unparseable_dates = int(parsed["unparseable"])

    if df.height == 0:
        return {
            "unparseable_published_at_count": unparseable_dates,
            "future_published_at_count": 0,
            "future_published_at_pct": 0.0,
            "invalid_url_count": 0,
            "domain_mismatch_count": 0,
            "domain_mismatch_pct": 0.0,
            "residual_html_count": 0,
            "residual_html_pct": 0.0,
            "below_min_words_count": 0,
            "word_count_min": 0,
            "word_count_p50": 0.0,
            "word_count_max": 0,
            "by_language": {},
        }

    total = df.height
    domain_ok = _domain_match_expr()
    metrics = df.select(
        (pl.col("published_at_utc") > pl.lit(future_cutoff)).fill_null(False).sum().alias("future_dates"),
        (~pl.col("url").fill_null("").str.contains(r"^https?://")).sum().alias("invalid_urls"),
        (~domain_ok).fill_null(False).sum().alias("domain_mismatches"),
        pl.col("body").fill_null("").str.contains(_RESIDUAL_HTML_REGEX).sum().alias("residual_html"),
        (pl.col("word_count") < min_words).sum().alias("below_min_words") if min_words > 0 else pl.lit(0).alias("below_min_words"),
        pl.col("word_count").min().alias("wc_min"),
        pl.col("word_count").median().alias("wc_p50"),
        pl.col("word_count").max().alias("wc_max"),
    ).to_dicts()[0]

    lang_rows = (
        df.group_by("language")
        .agg(pl.len().alias("articles"))
        .sort("articles", descending=True)
        .to_dicts()
    )

    future_count = int(metrics["future_dates"])
    mismatch_count = int(metrics["domain_mismatches"])
    html_count = int(metrics["residual_html"])

    return {
        "unparseable_published_at_count": unparseable_dates,
        "future_published_at_count": future_count,
        "future_published_at_pct": round((future_count / total) * 100.0, 2),
        "invalid_url_count": int(metrics["invalid_urls"]),
        "domain_mismatch_count": mismatch_count,
        "domain_mismatch_pct": round((mismatch_count / total) * 100.0, 2),
        "residual_html_count": html_count,
        "residual_html_pct": round((html_count / total) * 100.0, 2),
        "below_min_words_count": int(metrics["below_min_words"]),
        "word_count_min": int(metrics["wc_min"] or 0),
        "word_count_p50": float(metrics["wc_p50"] or 0.0),
        "word_count_max": int(metrics["wc_max"] or 0),
        "by_language": {str(r["language"]): int(r["articles"]) for r in lang_rows},
    }


def evaluate_quality_thresholds(
    report: dict[str, Any],
    *,
    thresholds: QualityThresholds | None = None,
) -> dict[str, Any]:
    """Evaluate quality metrics against thresholds and return ``ok`` / ``warning`` / ``fail``."""
    cfg = thresholds or QualityThresholds()
    warnings: list[str] = []
    failures: list[str] = []

    volumes = report["volumes"]
    nulls_after = report["nulls_after"]
    consistency = report["consistency"]

    if volumes["input_rows"] > 0 and volumes["output_rows"] < cfg.min_output_rows_when_input_positive:
        failures.append(
            f"output_rows={volumes['output_rows']} con input_rows={volumes['input_rows']}"
        )

    title_null_pct = float((nulls_after.get("title") or {}).get("pct", 0.0))
    if title_null_pct > cfg.max_null_title_pct:
        failures.append(f"title nulo={title_null_pct:.2f}% > {cfg.max_null_title_pct:.2f}%")

    pub_null_pct = float((nulls_after.get("published_at_utc") or {}).get("pct", 0.0))
    if pub_null_pct > cfg.max_null_published_at_fail_pct:
        failures.append(f"published_at_utc nulo={pub_null_pct:.2f}% > {cfg.max_null_published_at_fail_pct:.2f}%")
    elif pub_null_pct > cfg.max_null_published_at_warn_pct:
        warnings.append(f"published_at_utc nulo={pub_null_pct:.2f}% > {cfg.max_null_published_at_warn_pct:.2f}%")

    future_pct = float(consistency["future_published_at_pct"])
    if future_pct > cfg.max_future_dates_fail_pct:
        failures.append(f"fechas futuras={future_pct:.2f}% > {cfg.max_future_dates_fail_pct:.2f}%")
    elif future_pct > cfg.max_future_dates_warn_pct:
        warnings.append(f"fechas futuras={future_pct:.2f}% > {cfg.max_future_dates_warn_pct:.2f}%")

    html_pct = float(consistency["residual_html_pct"])
    if html_pct > cfg.max_residual_html_fail_pct:
        failures.append(f"HTML residual={html_pct:.2f}% > {cfg.max_residual_html_fail_pct:.2f}%")
    elif html_pct > cfg.max_residual_html_warn_pct:
        warnings.append(f"HTML residual={html_pct:.2f}% > {cfg.max_residual_html_warn_pct:.2f}%")

    mismatch_pct = float(consistency["domain_mismatch_pct"])
    if mismatch_pct > cfg.max_domain_mismatch_fail_pct:
        failures.append(f"dominio!=medio={mismatch_pct:.2f}% > {cfg.max_domain_mismatch_fail_pct:.2f}%")
    elif mismatch_pct > cfg.max_domain_mismatch_warn_pct:
        warnings.append(f"dominio!=medio={mismatch_pct:.2f}% > {cfg.max_domain_mismatch_warn_pct:.2f}%")

    status = "fail" if failures else ("warning" if warnings else "ok")
    return {
        "status": status,
        "warnings": warnings,
        "failures": failures,
        "thresholds": asdict(cfg),
    }


def build_quality_report(
    *,
    raw_df: pl.DataFrame,
    enriched_pre_filter_df: pl.DataFrame,
    pre_dedup_df: pl.DataFrame,
    transformed_df: pl.DataFrame,
    min_words: int = 25,
    thresholds: QualityThresholds | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Assemble the full per-run Polars data quality report."""
    report: dict[str, Any] = {
        "volumes": {
            "input_rows": raw_df.height,
            "filtered_non_editorial_or_short": max(0, raw_df.height - pre_dedup_df.height),
            "deduplicated_rows": max(0, pre_dedup_df.height - transformed_df.height),
            "output_rows": transformed_df.height,
            "discard_breakdown": compute_discard_breakdown(enriched_pre_filter_df, min_words=min_words),
        },
        "duplicates_before_dedup": compute_duplicate_profile(pre_dedup_df),
        "duplicates_after_dedup": compute_duplicate_profile(transformed_df),
        "nulls_before_transform": compute_null_profile(raw_df),
        "nulls_after": compute_null_profile(transformed_df),
        "consistency": compute_consistency_metrics(
            transformed_df,
            raw_df=raw_df,
            min_words=min_words,
            now_utc=now_utc,
        ),
    }
    evaluation = evaluate_quality_thresholds(report, thresholds=thresholds)
    report.update(evaluation)
    return report
