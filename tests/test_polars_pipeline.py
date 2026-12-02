"""Unit and integration tests for the egIA Polars transformation pipeline."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

import polars as pl

from pipeline.processing.clean_markdown import discover_markdown_files
from pipeline.processing.polars_pipeline import (
    load_articles_dataframe,
    records_to_dataframe,
    run_polars_pipeline,
    summarize_articles_df,
    transform_articles_df,
)


def _long_body(seed: str = "noticia", words: int = 35) -> str:
    return "# Titular de prueba\n\n" + " ".join(f"{seed}{i}" for i in range(words)) + "\n"


class PolarsPipelineTests(unittest.TestCase):
    def test_empty_dataframe_handling(self) -> None:
        empty = records_to_dataframe([])
        transformed, metrics = transform_articles_df(empty, min_words=25)
        summary = summarize_articles_df(transformed)
        self.assertEqual(transformed.height, 0)
        self.assertEqual(metrics["input_rows"], 0)
        self.assertEqual(metrics["output_rows"], 0)
        self.assertEqual(summary["total_articles"], 0)

    def test_timestamp_normalization_and_deduplication(self) -> None:
        records = [
            {
                "article_id": "id_offset",
                "media": "20Minutos ",
                "topic": "Politica_Nacional",
                "section": "Nacional",
                "title": "Ley de vivienda aprobada",
                "description": "",
                "url": "https://www.20minutos.es/nacional/ley_1_0.html",
                "authors": [" Redacción ", ""],
                "tags": ["Vivienda", "Congreso"],
                "source_global_urls": ["https://www.20minutos.es"],
                "published_at_raw": "2026-11-29T13:00:01+01:00",
                "modified_at_raw": "2026-11-29T14:00:00Z",
                "scraped_at_raw": "2026-11-29T16:17:12.205883+00:00",
                "cleaned_at_raw": "2026-11-30T08:19:47.652089+00:00",
                "language": "ES",
                "image_url": None,
                "source_origin": "scraped",
                "source_path": "a.md",
                "body": _long_body("ley", 30),
            },
            {
                # Duplicate of id_offset as seed_data; scraped must win
                "article_id": "id_offset",
                "media": "20minutos",
                "topic": "politica_nacional",
                "section": "Nacional",
                "title": "Ley de vivienda aprobada",
                "description": "seed",
                "url": "https://www.20minutos.es/nacional/ley_1_0.html",
                "authors": ["AGENCIAS"],
                "tags": [],
                "source_global_urls": [],
                "published_at_raw": "2026-11-29",
                "modified_at_raw": None,
                "scraped_at_raw": "2026-11-29",
                "cleaned_at_raw": None,
                "language": "es",
                "image_url": None,
                "source_origin": "seed_data",
                "source_path": "seed.md",
                "body": _long_body("seed", 30),
            },
            {
                # Naive Madrid datetime & date-only check
                "article_id": "id_date_only",
                "media": "lacuatro",
                "topic": "economia",
                "section": "Economía",
                "title": "Presupuestos del Estado",
                "description": "Resumen",
                "url": "https://www.mediasetinfinity.es/noticias/noticias-cuatro/presupuestos_MS1",
                "authors": [],
                "tags": [],
                "source_global_urls": [],
                "published_at_raw": "2026-11-23",
                "modified_at_raw": None,
                "scraped_at_raw": "2026-11-23T18:00:00",
                "cleaned_at_raw": None,
                "language": "es",
                "image_url": None,
                "source_origin": "scraped",
                "source_path": "b.md",
                "body": _long_body("eco", 40),
            },
            {
                # Short / below min_words -> should be filtered out
                "article_id": "id_short",
                "media": "rtve",
                "topic": "actualidad",
                "section": None,
                "title": "Nota breve",
                "description": None,
                "url": "https://www.rtve.es/noticias/20261129/breve/1.shtml",
                "authors": [],
                "tags": [],
                "source_global_urls": [],
                "published_at_raw": None,
                "modified_at_raw": None,
                "scraped_at_raw": None,
                "cleaned_at_raw": None,
                "language": "es",
                "image_url": None,
                "source_origin": "scraped",
                "source_path": "c.md",
                "body": "Solo cinco palabras aqui.",
            },
            {
                # Non-editorial 404 -> should be filtered out
                "article_id": "id_404",
                "media": "rtve",
                "topic": "actualidad",
                "section": None,
                "title": "404 Not Found",
                "description": None,
                "url": "https://www.rtve.es/noticias/404.shtml",
                "authors": [],
                "tags": [],
                "source_global_urls": [],
                "published_at_raw": None,
                "modified_at_raw": None,
                "scraped_at_raw": None,
                "cleaned_at_raw": None,
                "language": "es",
                "image_url": None,
                "source_origin": "scraped",
                "source_path": "d.md",
                "body": _long_body("error", 35),
            },
        ]

        df = records_to_dataframe(records)
        out, metrics = transform_articles_df(df, min_words=25)

        self.assertEqual(metrics["input_rows"], 5)
        self.assertEqual(metrics["filtered_non_editorial_or_short"], 2)
        self.assertEqual(metrics["deduplicated_rows"], 1)
        self.assertEqual(metrics["output_rows"], 2)

        by_id = {row["article_id"]: row for row in out.to_dicts()}
        self.assertEqual(by_id["id_offset"]["source_origin"], "scraped")
        self.assertEqual(by_id["id_offset"]["media"], "20minutos")
        self.assertEqual(by_id["id_offset"]["authors"], ["Redacción"])
        self.assertIsNone(by_id["id_offset"]["description"])
        self.assertEqual(str(by_id["id_offset"]["published_at_utc"].tzinfo), "UTC")
        self.assertEqual(by_id["id_date_only"]["published_date"], date(2026, 11, 23))

    def test_end_to_end_files_parquet_and_md_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "ingest" / "files"
            cleaned_dir = raw_dir / "cleaned"
            processed_dir = raw_dir / "processed"
            seed_dir = root / "data"

            cleaned_file = cleaned_dir / "20minutos" / "2026-11-29" / "art1.md"
            cleaned_file.parent.mkdir(parents=True, exist_ok=True)
            original_cleaned = (
                "---\n"
                "article_id: abc123\n"
                "media: 20minutos\n"
                "topic: politica_nacional\n"
                "section: Nacional\n"
                "title: Artículo de prueba\n"
                "url: https://www.20minutos.es/nacional/art_1_0.html\n"
                "author:\n- 20minutos\n"
                "published_at: '2026-11-29T12:00:00+01:00'\n"
                "scraped_at: '2026-11-29T16:00:00+00:00'\n"
                "cleaned_at: '2026-11-30T08:00:00+00:00'\n"
                "tags:\n- Política\n"
                "---\n\n"
                + _long_body("politica", 35)
            )
            cleaned_file.write_text(original_cleaned, encoding="utf-8")

            seed_file = seed_dir / "antena3" / "seed.md"
            seed_file.parent.mkdir(parents=True, exist_ok=True)
            original_seed = (
                "---\n"
                "title: Noticia semilla\n"
                "source: https://www.antena3.com/noticias/economia/seed_20261120abc.html\n"
                "author:\n- '[[AGENCIAS]]'\n"
                "published: 2026-11-20\n"
                "created: 2026-11-25\n"
                "tags:\n- clippings\n"
                "---\n\n"
                + _long_body("economia", 35)
            )
            seed_file.write_text(original_seed, encoding="utf-8")

            # Also ensure a markdown file inside processed_dir is ignored by clean_markdown
            (processed_dir / "ignored.md").parent.mkdir(parents=True, exist_ok=True)
            (processed_dir / "ignored.md").write_text("# Ignore me\n", encoding="utf-8")
            self.assertEqual(discover_markdown_files(raw_dir), [])

            summary = run_polars_pipeline(
                cleaned_dir=cleaned_dir,
                seed_data_dir=seed_dir,
                include_seed_data=True,
                output_dir=processed_dir,
                min_words=25,
            )

            self.assertEqual(summary["output_rows"], 2)
            self.assertEqual(summary["by_source_origin"], {"scraped": 1, "seed_data": 1})

            parquet_df = pl.read_parquet(processed_dir / "articles.parquet")
            self.assertEqual(parquet_df.height, 2)
            seed_row = parquet_df.filter(pl.col("source_origin") == "seed_data").to_dicts()[0]
            self.assertEqual(seed_row["authors"], ["AGENCIAS"])
            self.assertEqual(seed_row["topic"], "economia")

            written_summary = json.loads((processed_dir / "polars_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(written_summary["total_articles"], 2)

            # Original .md files were never altered
            self.assertEqual(cleaned_file.read_text(encoding="utf-8"), original_cleaned)
            self.assertEqual(seed_file.read_text(encoding="utf-8"), original_seed)


if __name__ == "__main__":
    unittest.main()
