"""Automated two-phase news scraper using Firecrawl v2.

Phase 1 (Discovery):
    Scrapes each global/section URL in ``data/url.txt`` with
    ``onlyMainContent=False`` and ``formats=["links"]``, then filters links
    using per-media editorial URL rules to keep news topics (política,
    economía, sociedad, ciencia/tecnología, internacional, etc.) and discard
    navigation, tags, legal, sports, lifestyle, and commercial pages.

Phase 2 (Article Extraction):
    Scrapes each newly discovered article URL with ``onlyMainContent=True``
    and ``formats=["markdown"]``, normalizes metadata + unified ``topic``,
    cleans cookie-wall noise, and saves each article as a ``.md`` file with
    YAML frontmatter under ``ingest/files/<media>/<YYYY-MM-DD>/`` (and
    optionally JSONL) ready for RAG indexing.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from ingest.firecrawl.client import FirecrawlClient, FirecrawlError
from ingest.sources.media_registry import (
    DEFAULT_EXCLUDED_SECTIONS,
    canonicalize_url,
    format_article_markdown,
    get_media_config,
    is_article_url,
    make_article_slug,
    normalize_article,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_URLS_FILE = PROJECT_ROOT / "data" / "url.txt"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "ingest" / "files"
DEFAULT_LOGS_DIR = PROJECT_ROOT / "ingest" / "logs"
SEEN_URLS_FILENAME = "seen_urls.json"


def setup_logging(logs_dir: Path, verbose: bool = False) -> logging.Logger:
    """Configure console and file logging."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / "scraper.log"
    level = logging.DEBUG if verbose else logging.INFO

    logger = logging.getLogger("egia.scraper")
    logger.setLevel(level)
    logger.handlers.clear()

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(fmt)
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(fmt)

    logger.addHandler(stream_handler)
    logger.addHandler(file_handler)
    return logger


def load_global_urls(
    urls_file: Path, selected_media: set[str] | None = None
) -> list[tuple[str, str]]:
    """Load ``(media_key, global_url)`` pairs from ``data/url.txt``."""
    entries: list[tuple[str, str]] = []
    for raw in urls_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        cfg = get_media_config(line)
        if cfg is None:
            continue
        if selected_media and cfg.key not in selected_media:
            continue
        entries.append((cfg.key, canonicalize_url(line)))
    return entries


def load_seen_urls(seen_path: Path) -> set[str]:
    """Load previously scraped canonical article URLs."""
    if not seen_path.exists():
        return set()
    try:
        data = json.loads(seen_path.read_text(encoding="utf-8"))
        return set(data) if isinstance(data, list) else set()
    except (ValueError, OSError):
        return set()


def save_seen_urls(seen_path: Path, seen: set[str]) -> None:
    """Atomically persist seen canonical URLs."""
    seen_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = seen_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(sorted(seen), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(seen_path)


def discover_article_urls(
    client: FirecrawlClient,
    global_entries: list[tuple[str, str]],
    *,
    workers: int,
    include_all_sections: bool,
    logger: logging.Logger,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, str]]]:
    """Discover and deduplicate editorial article URLs from global/section pages."""
    discovered: dict[str, dict[str, Any]] = {}
    discovery_errors: list[dict[str, str]] = []

    def _fetch_links(item: tuple[str, str]) -> tuple[str, str, list[str]]:
        media_key, g_url = item
        data = client.scrape(g_url, formats=["links"], only_main_content=False)
        return media_key, g_url, data.get("links", []) or []

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_fetch_links, entry): entry for entry in global_entries}
        for fut in as_completed(futures):
            media_key, g_url = futures[fut]
            try:
                _, _, links = fut.result()
            except Exception as exc:
                logger.warning("Discovery failed for [%s] %s: %s", media_key, g_url, exc)
                discovery_errors.append({"media": media_key, "url": g_url, "error": str(exc)})
                continue

            kept = 0
            for raw_link in links:
                ok, detected_media = is_article_url(
                    raw_link, include_all_sections=include_all_sections
                )
                if not ok or detected_media != media_key:
                    continue
                canonical = canonicalize_url(raw_link)
                if canonical not in discovered:
                    discovered[canonical] = {
                        "media": media_key,
                        "url": canonical,
                        "source_global_urls": [g_url],
                    }
                elif g_url not in discovered[canonical]["source_global_urls"]:
                    discovered[canonical]["source_global_urls"].append(g_url)
                kept += 1

            logger.info(
                "Discovery [%s] %s -> %d raw links, %d editorial articles",
                media_key,
                g_url,
                len(links),
                kept,
            )

    return discovered, discovery_errors


def apply_per_media_limit(
    candidates: list[dict[str, Any]], limit_per_media: int | None
) -> list[dict[str, Any]]:
    """Optionally cap the number of articles scraped per media outlet."""
    if limit_per_media is None or limit_per_media <= 0:
        return candidates
    counts: dict[str, int] = defaultdict(int)
    limited: list[dict[str, Any]] = []
    for item in candidates:
        media = item["media"]
        if counts[media] < limit_per_media:
            limited.append(item)
            counts[media] += 1
    return limited


def _article_date_folder(record: dict[str, Any], fallback_date: str) -> str:
    pub = record.get("published_at") or ""
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", str(pub))
    return m.group(1) if m else fallback_date


def _write_markdown_article(output_dir: Path, record: dict[str, Any], fallback_date: str) -> Path:
    date_folder = _article_date_folder(record, fallback_date)
    media_dir = output_dir / record["media"] / date_folder
    media_dir.mkdir(parents=True, exist_ok=True)
    slug = make_article_slug(record)
    md_path = media_dir / f"{slug}_{record['article_id']}.md"
    md_path.write_text(format_article_markdown(record), encoding="utf-8")
    return md_path


def run_once(
    *,
    urls_file: Path,
    output_dir: Path,
    logs_dir: Path,
    tz_name: str = "Europe/Madrid",
    selected_media: set[str] | None = None,
    selected_topics: set[str] | None = None,
    limit_per_media: int | None = None,
    workers: int = 4,
    include_all_sections: bool = False,
    output_format: str = "md",
    use_dedup: bool = True,
    dry_run: bool = False,
    firecrawl_url: str | None = None,
    logger: logging.Logger | None = None,
) -> dict[str, Any]:
    """Execute one complete discovery + scrape cycle and persist Markdown/JSONL results."""
    log = logger or setup_logging(logs_dir)
    t_start = time.monotonic()
    run_dt = datetime.now(ZoneInfo(tz_name))
    fallback_date = run_dt.strftime("%Y-%m-%d")

    client = FirecrawlClient(base_url=firecrawl_url)
    if not client.healthcheck():
        raise FirecrawlError(
            f"Firecrawl is unreachable at {client.base_url}. Run 'docker compose up -d' first."
        )

    global_entries = load_global_urls(urls_file, selected_media=selected_media)
    log.info("Starting scrape run (%d global URLs, workers=%d)", len(global_entries), workers)

    discovered, discovery_errors = discover_article_urls(
        client,
        global_entries,
        workers=workers,
        include_all_sections=include_all_sections,
        logger=log,
    )

    seen_path = output_dir / SEEN_URLS_FILENAME
    seen_urls = load_seen_urls(seen_path) if use_dedup else set()

    pending = [info for url, info in discovered.items() if url not in seen_urls]
    pending = apply_per_media_limit(pending, limit_per_media)

    by_media_discovered: dict[str, int] = defaultdict(int)
    for info in discovered.values():
        by_media_discovered[info["media"]] += 1

    by_media_pending: dict[str, int] = defaultdict(int)
    for info in pending:
        by_media_pending[info["media"]] += 1

    log.info(
        "Discovery summary: %d unique articles found, %d queued to scrape. By media: %s",
        len(discovered),
        len(pending),
        dict(sorted(by_media_pending.items())),
    )

    if dry_run:
        return {
            "dry_run": True,
            "discovered_total": len(discovered),
            "pending_total": len(pending),
            "discovered_by_media": dict(sorted(by_media_discovered.items())),
            "pending_by_media": dict(sorted(by_media_pending.items())),
            "discovery_errors": discovery_errors,
        }

    runs_dir = output_dir / "runs" / fallback_date
    runs_dir.mkdir(parents=True, exist_ok=True)
    stamp = run_dt.strftime("%H%M%S")
    summary_path = runs_dir / f"{stamp}_summary.json"
    jsonl_path = runs_dir / f"{stamp}_articles.jsonl"

    write_md = output_format in ("md", "both")
    write_jsonl = output_format in ("jsonl", "both")

    saved_articles: list[dict[str, Any]] = []
    skipped_offtopic = 0
    scrape_errors: list[dict[str, str]] = []
    newly_seen: set[str] = set()
    written_md_files: list[str] = []

    def _scrape_one(info: dict[str, Any]) -> dict[str, Any]:
        data = client.scrape(
            info["url"],
            formats=["markdown"],
            only_main_content=True,
            remove_base64_images=True,
        )
        scraped_at = datetime.now(timezone.utc).isoformat()
        return normalize_article(
            data,
            requested_url=info["url"],
            media_key=info["media"],
            source_global_urls=info["source_global_urls"],
            scraped_at=scraped_at,
        )

    jsonl_handle = jsonl_path.open("w", encoding="utf-8") if write_jsonl else None
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_scrape_one, item): item for item in pending}
            for fut in as_completed(futures):
                item = futures[fut]
                try:
                    record = fut.result()
                    if not record["markdown"]:
                        raise FirecrawlError("Empty markdown body returned")

                    # Post-check metadata section for outlets whose URL lacks section (e.g. g24/rtve)
                    sec_lower = (record.get("section") or "").strip().lower()
                    if not include_all_sections and sec_lower in DEFAULT_EXCLUDED_SECTIONS:
                        skipped_offtopic += 1
                        newly_seen.add(item["url"])
                        continue

                    if selected_topics and record["topic"] not in selected_topics:
                        skipped_offtopic += 1
                        continue

                    if write_md:
                        md_file = _write_markdown_article(output_dir, record, fallback_date)
                        written_md_files.append(str(md_file))
                    if jsonl_handle is not None:
                        jsonl_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                        jsonl_handle.flush()

                    saved_articles.append(record)
                    newly_seen.add(item["url"])
                    newly_seen.add(record["url"])
                except Exception as exc:
                    log.warning("Article scrape failed [%s] %s: %s", item["media"], item["url"], exc)
                    scrape_errors.append(
                        {"media": item["media"], "url": item["url"], "error": str(exc)}
                    )
    finally:
        if jsonl_handle is not None:
            jsonl_handle.close()

    if use_dedup and newly_seen:
        save_seen_urls(seen_path, seen_urls | newly_seen)

    scraped_by_media: dict[str, int] = defaultdict(int)
    scraped_by_topic: dict[str, int] = defaultdict(int)
    for rec in saved_articles:
        scraped_by_media[rec["media"]] += 1
        scraped_by_topic[rec["topic"]] += 1

    elapsed = round(time.monotonic() - t_start, 2)
    summary = {
        "run_started_at": run_dt.isoformat(),
        "duration_seconds": elapsed,
        "output_format": output_format,
        "global_urls_total": len(global_entries),
        "discovered_unique": len(discovered),
        "queued_to_scrape": len(pending),
        "saved_ok": len(saved_articles),
        "skipped_offtopic": skipped_offtopic,
        "scrape_errors_count": len(scrape_errors),
        "discovery_errors_count": len(discovery_errors),
        "discovered_by_media": dict(sorted(by_media_discovered.items())),
        "saved_by_media": dict(sorted(scraped_by_media.items())),
        "saved_by_topic": dict(sorted(scraped_by_topic.items())),
        "output_dir": str(output_dir),
        "output_jsonl": str(jsonl_path) if write_jsonl else None,
        "sample_md_files": written_md_files[:10],
        "discovery_errors": discovery_errors,
        "scrape_errors": scrape_errors,
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    log.info(
        "Run finished in %.2fs: saved %d/%d articles (offtopic=%d, errors=%d) -> %s",
        elapsed,
        len(saved_articles),
        len(pending),
        skipped_offtopic,
        len(scrape_errors),
        output_dir,
    )
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Firecrawl two-phase news scraper for egIA."
    )
    parser.add_argument(
        "--once",
        action="store_true",
        default=True,
        help="Run a single scrape cycle and exit (default behavior).",
    )
    parser.add_argument(
        "--tz",
        default="Europe/Madrid",
        help="IANA timezone for run timestamps and output folders (default: Europe/Madrid).",
    )
    parser.add_argument(
        "--urls-file",
        type=Path,
        default=DEFAULT_URLS_FILE,
        help=f"Path to global URLs list (default: {DEFAULT_URLS_FILE}).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for Markdown/JSONL output and seen_urls.json (default: {DEFAULT_OUTPUT_DIR}).",
    )
    parser.add_argument(
        "--logs-dir",
        type=Path,
        default=DEFAULT_LOGS_DIR,
        help=f"Directory for log files (default: {DEFAULT_LOGS_DIR}).",
    )
    parser.add_argument(
        "--format",
        choices=("md", "jsonl", "both"),
        default="md",
        help="Output format: Markdown with YAML frontmatter (md, default), jsonl, or both.",
    )
    parser.add_argument(
        "--media",
        nargs="+",
        help="Optional media keys to scrape (e.g. 20minutos antena3 rtve).",
    )
    parser.add_argument(
        "--topics",
        nargs="+",
        help="Optional unified topic filter (politica_nacional, economia, sociedad, ciencia_tecnologia, internacional, opinion, actualidad).",
    )
    parser.add_argument(
        "--limit-per-media",
        type=int,
        default=None,
        help="Maximum articles to scrape per media outlet in this run.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Parallel worker threads for Firecrawl requests (default: 4).",
    )
    parser.add_argument(
        "--include-all-sections",
        action="store_true",
        help="Include non-news sections (sports, recipes, cinema, lifestyle) excluded by default.",
    )
    parser.add_argument(
        "--no-dedup",
        action="store_true",
        help="Do not filter out or update seen_urls.json.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run Phase 1 (discovery) only and print counts without scraping article bodies.",
    )
    parser.add_argument(
        "--firecrawl-url",
        default=None,
        help="Override Firecrawl v2 base URL (default: http://localhost:3002/v2).",
    )
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logger = setup_logging(args.logs_dir, verbose=args.verbose)

    summary = run_once(
        urls_file=args.urls_file,
        output_dir=args.output_dir,
        logs_dir=args.logs_dir,
        tz_name=args.tz,
        selected_media=set(args.media) if args.media else None,
        selected_topics=set(args.topics) if args.topics else None,
        limit_per_media=args.limit_per_media,
        workers=args.workers,
        include_all_sections=args.include_all_sections,
        output_format=args.format,
        use_dedup=not args.no_dedup,
        dry_run=args.dry_run,
        firecrawl_url=args.firecrawl_url,
        logger=logger,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
