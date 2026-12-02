"""Unit tests for Firecrawl client, media registry, and resilient scraper execution."""

from __future__ import annotations

import hashlib
import json
import logging
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import requests

from ingest.firecrawl.client import FirecrawlClient, FirecrawlError
from ingest.scraper import news_scraper
from ingest.sources.media_registry import (
    canonicalize_url,
    is_article_url,
    normalize_article,
)


def _silent_logger() -> logging.Logger:
    logger = logging.getLogger("egia.scraper.test")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    return logger


class FirecrawlClientTests(unittest.TestCase):
    def test_scrape_wraps_request_exception_and_handles_null_data(self) -> None:
        client = FirecrawlClient(base_url="http://localhost:3002/v2")
        session = MagicMock()
        session.post.side_effect = requests.ReadTimeout("timed out")

        with patch.object(client, "_get_session", return_value=session):
            with self.assertRaises(FirecrawlError):
                client.scrape("https://example.com/a")

        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"success": True, "data": None}
        session.post.side_effect = None
        session.post.return_value = resp
        with patch.object(client, "_get_session", return_value=session):
            self.assertEqual(client.scrape("https://example.com/a"), {})

    def test_thread_local_sessions_are_isolated_per_thread(self) -> None:
        import threading

        client = FirecrawlClient(base_url="http://localhost:3002/v2")
        sessions: list[requests.Session] = []
        lock = threading.Lock()

        def _worker() -> None:
            s = client._get_session()
            with lock:
                sessions.append(s)

        threads = [threading.Thread(target=_worker) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(len({id(s) for s in sessions}), 3)


class MediaRegistryTests(unittest.TestCase):
    def test_filters_legal_podcast_uestudio_and_cartoons(self) -> None:
        self.assertEqual(
            is_article_url(
                "https://www.20minutos.es/lainformacion/aviso-legal-condiciones-generales_5268426_4.html"
            ),
            (False, None),
        )
        self.assertEqual(
            is_article_url(
                "https://www.20minutos.es/lainformacion/politica-privacidad_5268532_4.html"
            ),
            (False, None),
        )
        self.assertEqual(
            is_article_url(
                "https://www.larazon.es/podcast/consejos-ministros-electorales_202611256b06bd93c0d5c85b96c6d651.html"
            ),
            (False, None),
        )
        self.assertEqual(
            is_article_url(
                "https://www.elmundo.es/uestudio/2026/11/19/6afecaa2e85eceab198b4593.html"
            ),
            (False, None),
        )
        self.assertEqual(
            is_article_url(
                "https://www.eldiario.es/opinion/ganador_131_13704326.html"
            ),
            (False, None),
        )
        self.assertEqual(
            is_article_url(
                "https://www.elmundo.es/ofertas-regalos/2026/11/29/6b0be21d21efa0ff488b459a.html"
            ),
            (False, None),
        )
        self.assertEqual(
            is_article_url(
                "https://www.elcorreo.com/de-tiendas/black-friday/black-friday-ikea-20261130111012-ntrc.html"
            ),
            (False, None),
        )
        self.assertEqual(
            is_article_url(
                "https://www.20minutos.es/nacional/las-mejores-vinetas-nani_4071845_1.html"
            ),
            (False, None),
        )
        # Real economic reporting about Black Friday must NOT be blocked
        self.assertEqual(
            is_article_url(
                "https://www.antena3.com/noticias/economia/cada-espanol-gastara-media-175-euros-black-friday_202611246b05cbb6f6da642efef9c1a8.html"
            ),
            (True, "antena3"),
        )
        self.assertEqual(
            is_article_url(
                "https://www.eldiario.es/politica/articulo-real_1_13704326.html"
            ),
            (True, "eldiario"),
        )

    def test_canonicalizes_www_elpais_and_normalizes_g24_dates_larazon_author_and_lang(self) -> None:
        self.assertEqual(
            canonicalize_url("https://www.elpais.com/espana/2026-11-30/nota.html#top?utm=1"),
            "https://elpais.com/espana/2026-11-30/nota.html",
        )

        g24_record = normalize_article(
            {
                "markdown": (
                    "### OPINIÓN\n\n"
                    "María Bastida 26/11/2026 08:09\n\n"
                    "Texto de opinión económica suficiente."
                ),
                "metadata": {"title": "A festa non se negocia - G24", "language": "gl_ES"},
            },
            requested_url="https://www.g24.gal/-/a-festa",
            media_key="g24",
            source_global_urls=["https://www.g24.gal/economia"],
            scraped_at="2026-11-30T12:00:00+00:00",
        )
        self.assertEqual(g24_record["published_at"], "2026-11-26T08:09:00")
        self.assertEqual(g24_record["author"], ["María Bastida"])
        self.assertEqual(g24_record["section"], "Opinión")
        self.assertEqual(g24_record["topic"], "opinion")
        self.assertEqual(g24_record["language"], "gl")

        # Geographic desk ('Nacional') should yield to specific topic tags ('Vivienda')
        geo_override = normalize_article(
            {
                "markdown": "Noticia sobre alquiler y vivienda en España.",
                "metadata": {
                    "title": "Crisis de la vivienda | 20minutos",
                    "article:section": "Nacional",
                    "article:tag": ["Vivienda", "Alquiler", "España"],
                },
            },
            requested_url="https://www.20minutos.es/nacional/vivienda_123_0.html",
            media_key="20minutos",
            source_global_urls=["https://www.20minutos.es/nacional/"],
            scraped_at="2026-11-30T12:00:00+00:00",
        )
        self.assertEqual(geo_override["topic"], "economia")

        lr_record = normalize_article(
            {
                "markdown": (
                    "# Titular\n\n"
                    "* [Redacción Sociedad](https://www.larazon.es/autor/redaccion-ed-sociedad/)\n\n"
                    "Cuerpo de la noticia."
                ),
                "metadata": {"language": "spanish"},
            },
            requested_url="https://www.larazon.es/sociedad/nota_202611306b0d09ed50b7057c6d19e170.html",
            media_key="larazon",
            source_global_urls=["https://www.larazon.es/"],
            scraped_at="2026-11-30T12:00:00+00:00",
        )
        self.assertEqual(lr_record["title"], "Titular")
        self.assertEqual(lr_record["author"], ["Redacción Sociedad"])
        self.assertEqual(lr_record["language"], "es")


class NewsScraperResilienceTests(unittest.TestCase):
    def test_status_retry_handles_string_status_and_transient_firecrawl_errors(self) -> None:
        client = MagicMock(spec=FirecrawlClient)
        client.scrape.side_effect = [
            FirecrawlError("Scrape failed (502) for https://example.com: bad gateway"),
            {"metadata": {"statusCode": "403"}, "markdown": ""},
            {"metadata": {"statusCode": 200}, "markdown": "Contenido válido"},
        ]
        with patch("ingest.scraper.news_scraper.time.sleep"):
            data = news_scraper._scrape_with_status_retry(
                client,
                "https://example.com",
                formats=["markdown"],
                only_main_content=True,
                retry_delays=(0.01, 0.01),
            )
        self.assertEqual(data["markdown"], "Contenido válido")
        self.assertEqual(client.scrape.call_count, 3)
        # Attempt 3 (after 403) should have enabled mobile=True
        self.assertTrue(client.scrape.call_args_list[2].kwargs.get("mobile"))

        client.scrape.reset_mock()
        client.scrape.side_effect = FirecrawlError("Target returned HTTP 404 for https://example.com")
        with self.assertRaises(FirecrawlError):
            news_scraper._scrape_with_status_retry(
                client,
                "https://example.com",
                formats=["markdown"],
                only_main_content=True,
                retry_delays=(0.01, 0.01),
            )
        self.assertEqual(client.scrape.call_count, 1)

    def test_recovers_state_from_disk_and_checkpoints_on_partial_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            urls_file = root / "url.txt"
            urls_file.write_text("https://www.rtve.es/noticias/\n", encoding="utf-8")
            output_dir = root / "files"
            logs_dir = root / "logs"

            # Pre-existing article on disk without seen_urls.json or scraper_state.json
            existing_url = "https://www.rtve.es/noticias/20261130/existente/100001.shtml"
            existing_id = hashlib.sha256(existing_url.encode("utf-8")).hexdigest()[:16]
            existing_dir = output_dir / "rtve" / "2026-11-30"
            existing_dir.mkdir(parents=True, exist_ok=True)
            (existing_dir / f"existente_{existing_id}.md").write_text(
                "---\n"
                f"article_id: {existing_id}\n"
                "media: rtve\n"
                "title: Existente\n"
                f"url: {existing_url}\n"
                "---\n\n# Existente\n\nCuerpo ya descargado.\n",
                encoding="utf-8",
            )

            today_str = datetime.now(ZoneInfo("Europe/Madrid")).strftime("%Y%m%d")
            today_iso = datetime.now(ZoneInfo("Europe/Madrid")).strftime("%Y-%m-%d")
            new_ok_url = f"https://www.rtve.es/noticias/{today_str}/nueva-ok/100002.shtml"
            new_fail_url = f"https://www.rtve.es/noticias/{today_str}/nueva-fail/100003.shtml"

            fake_client = MagicMock(spec=FirecrawlClient)
            fake_client.base_url = "http://localhost:3002/v2"
            fake_client.healthcheck.return_value = True

            def _fake_scrape(url: str, **kwargs: object) -> dict[str, object]:
                if url == "https://www.rtve.es/noticias/":
                    return {"links": [existing_url, new_ok_url, new_fail_url], "metadata": {"statusCode": 200}}
                if url == new_ok_url:
                    return {
                        "markdown": "Texto completo de la noticia nueva para verificar guardado.",
                        "metadata": {
                            "statusCode": 200,
                            "title": "Nueva noticia - RTVE.es",
                            "date": f"{today_iso}T10:15:00+01:00",
                        },
                    }
                if url == new_fail_url:
                    return {"markdown": "", "metadata": {"statusCode": 403}}
                raise AssertionError(f"Unexpected re-scrape of already-saved URL: {url}")

            fake_client.scrape.side_effect = _fake_scrape

            with patch("ingest.scraper.news_scraper.FirecrawlClient", return_value=fake_client), patch(
                "ingest.scraper.news_scraper.time.sleep"
            ):
                summary = news_scraper.run_once(
                    urls_file=urls_file,
                    output_dir=output_dir,
                    logs_dir=logs_dir,
                    workers=2,
                    domain_delay_scale=0.0,
                    logger=_silent_logger(),
                )

            self.assertTrue(summary["completed"])
            # Recovered state from disk -> not initial run, and existing_url was NOT scraped again
            self.assertFalse(summary["initial_run"])
            self.assertEqual(summary["queued_to_scrape"], 2)
            self.assertEqual(summary["saved_ok"], 1)
            self.assertEqual(summary["scrape_errors_count"], 1)

            seen = json.loads((output_dir / "seen_urls.json").read_text(encoding="utf-8"))
            self.assertIn(existing_url, seen)
            self.assertIn(new_ok_url, seen)
            self.assertNotIn(new_fail_url, seen)

            state = json.loads((output_dir / "scraper_state.json").read_text(encoding="utf-8"))
            self.assertTrue(state["initial_backfill_done"])
            self.assertIn(existing_id, state["seen_article_ids"])

    def test_today_only_falls_back_to_url_date_and_does_not_blacklist_missing_dates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            urls_file = root / "url.txt"
            urls_file.write_text("https://orain.eus/es/\nhttps://www.g24.gal/\n", encoding="utf-8")
            output_dir = root / "files"
            logs_dir = root / "logs"

            now_madrid = datetime.now(ZoneInfo("Europe/Madrid"))
            y, m, d = now_madrid.strftime("%Y"), now_madrid.strftime("%m"), now_madrid.strftime("%d")
            eitb_url = f"https://orain.eus/es/politica/{y}/{m}/{d}/noticia-hoy/"
            g24_nodate_url = "https://www.g24.gal/-/noticia-sin-fecha"

            fake_client = MagicMock(spec=FirecrawlClient)
            fake_client.base_url = "http://localhost:3002/v2"
            fake_client.healthcheck.return_value = True

            def _fake_scrape(url: str, **kwargs: object) -> dict[str, object]:
                if url == "https://orain.eus/es/":
                    return {"links": [eitb_url], "metadata": {"statusCode": 200}}
                if url == "https://www.g24.gal/":
                    return {"links": [g24_nodate_url], "metadata": {"statusCode": 200}}
                if url == eitb_url:
                    return {
                        "markdown": "Cuerpo válido de EITB sin meta fecha pero con fecha en URL.",
                        "metadata": {"statusCode": 200, "title": "Noticia EITB | ORAIN"},
                    }
                if url == g24_nodate_url:
                    return {
                        "markdown": "Cuerpo de noticia sin fecha en metadatos ni URL.",
                        "metadata": {"statusCode": 200, "title": "Sin fecha - G24"},
                    }
                return {"metadata": {"statusCode": 404}}

            fake_client.scrape.side_effect = _fake_scrape

            with patch("ingest.scraper.news_scraper.FirecrawlClient", return_value=fake_client):
                summary = news_scraper.run_once(
                    urls_file=urls_file,
                    output_dir=output_dir,
                    logs_dir=logs_dir,
                    today_only=True,
                    workers=2,
                    domain_delay_scale=0.0,
                    logger=_silent_logger(),
                )

            self.assertEqual(summary["saved_ok"], 1)
            self.assertEqual(summary["skipped_old_date"], 1)
            seen = json.loads((output_dir / "seen_urls.json").read_text(encoding="utf-8"))
            self.assertIn(eitb_url, seen)
            # Missing date must NOT be permanently blacklisted as old
            self.assertNotIn(g24_nodate_url, seen)

    def test_interrupted_run_persists_partial_seen_urls_and_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            urls_file = root / "url.txt"
            urls_file.write_text("https://www.rtve.es/noticias/\n", encoding="utf-8")
            output_dir = root / "files"
            logs_dir = root / "logs"

            url1 = "https://www.rtve.es/noticias/20261130/uno/100001.shtml"
            url2 = "https://www.rtve.es/noticias/20261130/dos/100002.shtml"

            fake_client = MagicMock(spec=FirecrawlClient)
            fake_client.base_url = "http://localhost:3002/v2"
            fake_client.healthcheck.return_value = True

            def _fake_scrape(url: str, **kwargs: object) -> dict[str, object]:
                if url == "https://www.rtve.es/noticias/":
                    return {"links": [url1, url2], "metadata": {"statusCode": 200}}
                return {
                    "markdown": "Cuerpo de prueba válido para checkpoint parcial.",
                    "metadata": {
                        "statusCode": 200,
                        "title": f"Título {url.rsplit('/', 1)[-1]} - RTVE.es",
                        "date": "2026-11-30T10:00:00+01:00",
                    },
                }

            fake_client.scrape.side_effect = _fake_scrape

            with patch("ingest.scraper.news_scraper.FirecrawlClient", return_value=fake_client), patch(
                "ingest.scraper.news_scraper._write_markdown_article",
                side_effect=[output_dir / "one.md", KeyboardInterrupt()],
            ):
                with self.assertRaises(KeyboardInterrupt):
                    news_scraper.run_once(
                        urls_file=urls_file,
                        output_dir=output_dir,
                        logs_dir=logs_dir,
                        workers=1,
                        domain_delay_scale=0.0,
                        logger=_silent_logger(),
                    )

            seen = json.loads((output_dir / "seen_urls.json").read_text(encoding="utf-8"))
            self.assertEqual(len(seen), 1)
            state = json.loads((output_dir / "scraper_state.json").read_text(encoding="utf-8"))
            self.assertFalse(state["initial_backfill_done"])
            summaries = list((output_dir / "runs").rglob("*_summary.json"))
            self.assertEqual(len(summaries), 1)
            summary = json.loads(summaries[0].read_text(encoding="utf-8"))
            self.assertFalse(summary["completed"])
            self.assertEqual(summary["saved_ok"], 1)

    def test_filters_webcams_and_generic_entertainment_before_saving(self) -> None:
        self.assertTrue(
            news_scraper._is_non_editorial_record(
                {
                    "media": "g24",
                    "section": None,
                    "topic": "actualidad",
                    "image_url": "https://www.g24.gal/prog24/ARQUIVO/CAMARAS_WEB/aguarda.jpg",
                    "markdown": "Cámara web situada no monte de Santa Trega.",
                    "tags": [],
                }
            )
        )
        self.assertTrue(
            news_scraper._is_non_editorial_record(
                {
                    "media": "rtve",
                    "section": "NOTICIAS",
                    "topic": "actualidad",
                    "image_url": "",
                    "markdown": "Especial interactivo de música.",
                    "tags": ["Reportajes", "Música", "Cultura"],
                }
            )
        )
        self.assertTrue(
            news_scraper._is_non_editorial_record(
                {
                    "media": "g24",
                    "title": "Real Madrid 1-2 Alavés",
                    "section": None,
                    "topic": "actualidad",
                    "image_url": "",
                    "markdown": "O Alavés sorprende no Bernabeu.",
                    "tags": [],
                }
            )
        )
        self.assertFalse(
            news_scraper._is_non_editorial_record(
                {
                    "media": "rtve",
                    "section": "NOTICIAS",
                    "topic": "sociedad",
                    "image_url": "",
                    "markdown": "Noticia de derechos LGTBIQ+ y sociedad.",
                    "tags": ["Cine", "Sociedad"],
                }
            )
        )


if __name__ == "__main__":
    unittest.main()
