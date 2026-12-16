"""Unit tests for Polars ingestion quality validation and threshold checks."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from pipeline.processing.polars_pipeline import (
    _filter_editorial_lf,
    _normalize_and_enrich_lf,
    _deduplicate_articles_lf,
    records_to_dataframe,
    run_polars_pipeline,
)
from pipeline.processing.quality import QualityThresholds, build_quality_report


def _rec(**overrides):
    base = {
        "article_id": "a1",
        "media": "elpais",
        "topic": "economia",
        "section": "economia",
        "title": "El PIB crece un 2% en el trimestre",
        "description": "Resumen económico",
        "url": "https://elpais.com/economia/2026-12-16/pib.html",
        "authors": ["Ana Pérez"],
        "tags": ["economia"],
        "source_global_urls": [],
        "published_at_raw": "2026-12-16T08:00:00Z",
        "modified_at_raw": None,
        "scraped_at_raw": "2026-12-16T09:00:00Z",
        "cleaned_at_raw": "2026-12-16T09:05:00Z",
        "language": "es",
        "image_url": None,
        "source_origin": "scraped",
        "source_path": "/tmp/a1.md",
        "body": " ".join(["economía"] * 35),
    }
    base.update(overrides)
    return base


class PolarsQualityTests(unittest.TestCase):
    def test_quality_report_captures_duplicates_nulls_and_consistency(self) -> None:
        raw_records = [
            _rec(article_id="a1", url="https://elpais.com/economia/a1.html", title="Noticia uno"),
            # Duplicate article_id
            _rec(article_id="a1", url="https://elpais.com/economia/a1-dup.html", title="Noticia uno dup"),
            # Future date + residual HTML + domain mismatch (declared elpais, url elmundo)
            _rec(
                article_id="a2",
                media="elpais",
                url="https://www.elmundo.es/economia/a2.html",
                title="Noticia con anomalías",
                published_at_raw="2099-01-01T10:00:00Z",
                body="<div>Texto con HTML residual</div> " + " ".join(["dato"] * 30),
            ),
            # Short non-editorial row filtered out before dedup
            _rec(
                article_id="a3",
                url="https://elpais.com/aviso-legal",
                title="Aviso legal",
                body="Texto corto",
            ),
            # Unparseable date
            _rec(
                article_id="a4",
                media="rtve",
                url="https://www.rtve.es/noticias/20261216/a4/123.shtml",
                title="Noticia sin fecha válida",
                published_at_raw="fecha-invalida",
            ),
        ]
        raw_df = records_to_dataframe(raw_records)
        enriched = _normalize_and_enrich_lf(raw_df.lazy()).collect()
        pre_dedup = _filter_editorial_lf(enriched.lazy(), min_words=25).collect()
        transformed = _deduplicate_articles_lf(pre_dedup.lazy()).collect()

        report = build_quality_report(
            raw_df=raw_df,
            enriched_pre_filter_df=enriched,
            pre_dedup_df=pre_dedup,
            transformed_df=transformed,
            min_words=25,
            now_utc=datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(report["volumes"]["input_rows"], 5)
        self.assertEqual(report["volumes"]["filtered_non_editorial_or_short"], 1)
        self.assertEqual(report["volumes"]["deduplicated_rows"], 1)
        self.assertEqual(report["volumes"]["output_rows"], 3)
        self.assertEqual(report["volumes"]["discard_breakdown"]["non_editorial_title_or_url"], 1)

        self.assertEqual(report["duplicates_before_dedup"]["duplicate_article_id"], 1)
        self.assertEqual(report["duplicates_after_dedup"]["duplicate_article_id"], 0)
        self.assertEqual(report["duplicates_after_dedup"]["duplicate_url"], 0)

        self.assertEqual(report["consistency"]["unparseable_published_at_count"], 1)
        self.assertEqual(report["consistency"]["future_published_at_count"], 1)
        self.assertEqual(report["consistency"]["domain_mismatch_count"], 1)
        self.assertEqual(report["consistency"]["residual_html_count"], 1)
        self.assertEqual(report["nulls_after"]["published_at_utc"]["null_or_empty"], 1)
        self.assertEqual(report["status"], "fail")
        self.assertTrue(report["failures"])

    def test_run_polars_pipeline_writes_quality_report_and_strict_mode_raises_on_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cleaned_dir = root / "cleaned"
            out_dir = root / "processed"
            art_path = cleaned_dir / "elpais" / "2026-12-16" / "bad.md"
            art_path.parent.mkdir(parents=True, exist_ok=True)
            art_path.write_text(
                "---\n"
                "article_id: bad1\n"
                "media: elpais\n"
                "topic: economia\n"
                "title: Artículo con HTML residual\n"
                "url: https://elpais.com/economia/bad1.html\n"
                "published_at: 2026-12-16T08:00:00Z\n"
                "---\n\n"
                "<p>Contenido con etiqueta HTML residual</p> " + " ".join(["palabra"] * 30) + "\n",
                encoding="utf-8",
            )

            summary = run_polars_pipeline(
                cleaned_dir=cleaned_dir,
                include_seed_data=False,
                output_dir=out_dir,
                min_words=25,
            )
            self.assertIn("quality_report", summary)
            self.assertGreaterEqual(summary["processing_duration_ms"], 0)
            self.assertEqual(summary["quality_report"]["consistency"]["residual_html_count"], 1)
            self.assertTrue(Path(summary["output_quality_run"]).exists())

            persisted = json.loads(Path(summary["output_summary"]).read_text(encoding="utf-8"))
            self.assertEqual(persisted["quality_report"]["status"], "fail")

            with self.assertRaises(ValueError):
                run_polars_pipeline(
                    cleaned_dir=cleaned_dir,
                    include_seed_data=False,
                    output_dir=out_dir,
                    min_words=25,
                    quality_thresholds=QualityThresholds(max_residual_html_fail_pct=0.0),
                    fail_on_quality_error=True,
                )


if __name__ == "__main__":
    unittest.main()
