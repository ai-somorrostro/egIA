"""Unit and optional integration tests for the egIA PostgreSQL storage layer."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline.processing.polars_pipeline import records_to_dataframe, transform_articles_df
from storage.postgres.db import (
    DEFAULT_INIT_DIR,
    PostgresConfig,
    get_connection,
    normalize_author,
    normalize_tag_slug,
    normalize_title,
    prepare_relational_batch,
    sync_polars_dataframe,
)
from storage.postgres.queries import (
    benchmark_queries,
    get_article_fact_checks,
    get_daily_articles_report,
    get_media_stats,
    get_top_tags,
    save_fact_check,
    search_articles_fulltext,
    search_articles_similar_title,
)


def _sample_body(seed: str = "vivienda", words: int = 35) -> str:
    return "# Titular\n\n" + " ".join(f"{seed}{i}" for i in range(words)) + "\n"


def _postgres_is_reachable() -> bool:
    if os.getenv("EGIA_RUN_PG_TESTS") != "1":
        return False
    try:
        with get_connection(PostgresConfig.from_env()) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
        return True
    except Exception:
        return False


class PostgresRelationalMappingTests(unittest.TestCase):
    def test_init_sql_files_present_and_define_core_objects(self) -> None:
        schema_sql = (DEFAULT_INIT_DIR / "01_schema.sql").read_text(encoding="utf-8")
        seed_sql = (DEFAULT_INIT_DIR / "02_seed_catalogs.sql").read_text(encoding="utf-8")

        for table in (
            "media_sources",
            "topics",
            "articles",
            "authors",
            "article_authors",
            "tags",
            "article_tags",
            "article_source_urls",
            "pipeline_runs",
            "fact_checks",
        ):
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {table}", schema_sql)

        for idx in (
            "idx_articles_media_published",
            "idx_articles_topic_published",
            "idx_articles_published_date",
            "idx_articles_search_vector",
            "idx_articles_title_trgm",
            "idx_article_authors_author",
            "idx_article_tags_tag",
        ):
            self.assertIn(idx, schema_sql)

        self.assertIn("20minutos", seed_sql)
        self.assertIn("politica_nacional", seed_sql)

    def test_prepare_relational_batch_deduplicates_nested_lists(self) -> None:
        df_raw = records_to_dataframe(
            [
                {
                    "article_id": "pg_test_001",
                    "media": "20Minutos",
                    "topic": "Politica_Nacional",
                    "section": "Nacional",
                    "title": "Ley de Vivienda aprobada en el Congreso!",
                    "description": "Resumen parlamentario sobre la ley de vivienda.",
                    "url": "https://www.20minutos.es/nacional/ley_vivienda_1_0.html",
                    "authors": ["Ana Pérez", "ana  pérez", "Carlos Ruiz"],
                    "tags": ["Vivienda", "vivienda", "Congreso de los Diputados"],
                    "source_global_urls": [
                        "https://www.20minutos.es/",
                        "https://www.20minutos.es/",
                        "not-a-url",
                    ],
                    "published_at_raw": "2026-11-29T12:00:00+01:00",
                    "modified_at_raw": None,
                    "scraped_at_raw": "2026-11-29T16:00:00+00:00",
                    "cleaned_at_raw": "2026-11-29T16:05:00+00:00",
                    "language": "es",
                    "image_url": None,
                    "source_origin": "scraped",
                    "source_path": "/tmp/a.md",
                    "body": _sample_body("vivienda", 35),
                }
            ]
        )
        transformed, metrics = transform_articles_df(df_raw, min_words=25)
        self.assertEqual(metrics["output_rows"], 1)

        batch = prepare_relational_batch(transformed)
        self.assertEqual(len(batch["articles"]), 1)
        self.assertEqual(len(batch["authors"]), 2)
        self.assertEqual(
            batch["article_authors"],
            [
                ("pg_test_001", normalize_author("Ana Pérez"), 1),
                ("pg_test_001", normalize_author("Carlos Ruiz"), 2),
            ],
        )
        self.assertEqual(len(batch["tags"]), 2)
        self.assertEqual(
            batch["article_tags"],
            [
                ("pg_test_001", normalize_tag_slug("Vivienda")),
                ("pg_test_001", normalize_tag_slug("Congreso de los Diputados")),
            ],
        )
        self.assertEqual(
            batch["article_source_urls"],
            [("pg_test_001", "https://www.20minutos.es/")],
        )
        self.assertEqual(
            batch["articles"][0][5],
            normalize_title("Ley de Vivienda aprobada en el Congreso!"),
        )


class PostgresConfigTests(unittest.TestCase):
    def test_from_env_has_no_hardcoded_secret_and_requires_password(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "EGIA_POSTGRES_HOST": "",
                "EGIA_POSTGRES_PASSWORD": "",
                "EGIA_DATABASE_URL": "",
            },
            clear=False,
        ):
            cfg = PostgresConfig.from_env()
        self.assertEqual(cfg.host, "localhost")
        self.assertEqual(cfg.password, "")
        with self.assertRaises(ValueError):
            cfg.connect_kwargs()


@unittest.skipUnless(
    _postgres_is_reachable(),
    "Live PostgreSQL integration test requires EGIA_RUN_PG_TESTS=1 and a running egia-postgres instance.",
)
class PostgresLiveIntegrationTests(unittest.TestCase):
    def test_idempotent_upsert_queries_and_fact_checks(self) -> None:
        df_raw = records_to_dataframe(
            [
                {
                    "article_id": "it_pg_art_01",
                    "media": "20minutos",
                    "topic": "politica_nacional",
                    "section": "Nacional",
                    "title": "Prueba integración PostgreSQL vivienda",
                    "description": "Texto de prueba para verificar índice GIN y trigramas.",
                    "url": "https://www.20minutos.es/nacional/prueba_pg_integration_01_0.html",
                    "authors": ["Equipo egIA"],
                    "tags": ["Vivienda", "PostgreSQL"],
                    "source_global_urls": ["https://www.20minutos.es/"],
                    "published_at_raw": "2026-11-30T10:00:00+01:00",
                    "modified_at_raw": None,
                    "scraped_at_raw": "2026-11-30T10:05:00+00:00",
                    "cleaned_at_raw": "2026-11-30T10:06:00+00:00",
                    "language": "es",
                    "image_url": None,
                    "source_origin": "scraped",
                    "source_path": "/tmp/it_pg_art_01.md",
                    "body": _sample_body("vivienda", 40) + " vivienda alquiler congreso",
                }
            ]
        )
        transformed, _ = transform_articles_df(df_raw, min_words=25)

        with get_connection(PostgresConfig.from_env()) as conn:
            try:
                res1 = sync_polars_dataframe(transformed, conn=conn, init_schema=True)
                res2 = sync_polars_dataframe(transformed, conn=conn, init_schema=False)
                self.assertEqual(res1["upserted_articles"], 1)
                self.assertEqual(res2["upserted_articles"], 1)

                ft = search_articles_fulltext(conn, "vivienda alquiler")
                self.assertTrue(any(r["article_id"] == "it_pg_art_01" for r in ft))

                sim = search_articles_similar_title(conn, "Prueba integracion PostgreSQL vivienda")
                self.assertTrue(any(r["article_id"] == "it_pg_art_01" for r in sim))

                daily = get_daily_articles_report(conn)
                self.assertGreaterEqual(len(daily), 1)
                stats = get_media_stats(conn)
                self.assertGreaterEqual(len(stats), 1)
                tags = get_top_tags(conn)
                self.assertGreaterEqual(len(tags), 1)

                fc_id = save_fact_check(
                    conn,
                    article_id="it_pg_art_01",
                    claim_text="Afirmación de prueba",
                    verdict="true",
                    confidence=0.95,
                    source_api="test-suite",
                    explanation="Verificado en test de integración.",
                    evidence_urls=["https://www.20minutos.es/"],
                )
                fcs = get_article_fact_checks(conn, "it_pg_art_01")
                self.assertTrue(any(fc["fact_check_id"] == fc_id for fc in fcs))

                bench = benchmark_queries(conn)
                self.assertEqual(len(bench), 5)
            finally:
                with conn.transaction():
                    with conn.cursor() as cur:
                        cur.execute("DELETE FROM fact_checks WHERE article_id = %s;", ("it_pg_art_01",))
                        cur.execute("DELETE FROM articles WHERE article_id = %s;", ("it_pg_art_01",))


if __name__ == "__main__":
    unittest.main()
