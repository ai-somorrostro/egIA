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
import hashlib
import json
import logging
import random
import re
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import unicodedata
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import yaml

from ingest.firecrawl.client import FirecrawlClient, FirecrawlError
from ingest.sources.media_registry import (
    DEFAULT_EXCLUDED_SECTIONS,
    MEDIA_CONFIGS,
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
STATE_FILENAME = "scraper_state.json"
_IGNORED_OUTPUT_DIRS = frozenset({"runs", "cleaned", "processed"})
_CHECKPOINT_INTERVAL = 25
_TRANSIENT_STATUS_CODES = frozenset({403, 429, 500, 502, 503, 504})
_TRANSIENT_ERROR_MARKERS = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "timeout",
    "timed out",
    "request error",
    "connection",
)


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
    urls_file: Path,
    selected_media: set[str] | None = None,
    logger: logging.Logger | None = None,
) -> list[tuple[str, str]]:
    """Load ``(media_key, global_url)`` pairs from ``data/url.txt``."""
    if not urls_file.exists():
        raise FileNotFoundError(f"Global URLs file not found: {urls_file}")

    if selected_media:
        known_keys = {cfg.key for cfg in MEDIA_CONFIGS.values()}
        unknown = sorted(selected_media - known_keys)
        if unknown and logger is not None:
            logger.warning(
                "Unknown media key(s) in --media: %s (valid: %s)",
                ", ".join(unknown),
                ", ".join(sorted(known_keys)),
            )

    entries: list[tuple[str, str]] = []
    for raw in urls_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        cfg = get_media_config(line)
        if cfg is None:
            if logger is not None:
                logger.warning("Skipping unconfigured global URL in %s: %s", urls_file, line)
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


def _normalize_title_key(media: str, title: str | None) -> str:
    """Build a normalized ``media::title`` deduplication key."""
    if not title:
        return ""
    norm = unicodedata.normalize("NFKC", title).lower()
    norm = re.sub(r"[^a-z0-9áéíóúüñ]+", " ", norm).strip()
    return f"{media}::{norm}" if norm else ""


def load_scraper_state(state_path: Path, seen_urls: set[str]) -> dict[str, Any]:
    """Load persistent scraper state (initial backfill flag, seen IDs, and seen titles)."""
    default_state: dict[str, Any] = {
        "initial_backfill_done": bool(seen_urls),
        "first_run_at": None,
        "last_run_at": None,
        "seen_article_ids": [],
        "seen_media_titles": [],
    }
    if not state_path.exists():
        return default_state
    try:
        loaded = json.loads(state_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            return default_state
        default_state.update(loaded)
        return default_state
    except (ValueError, OSError):
        return default_state


def save_scraper_state(state_path: Path, state: dict[str, Any]) -> None:
    """Atomically persist scraper state."""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = state_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(state_path)


def scan_existing_articles_state(
    output_dir: Path,
) -> tuple[set[str], set[str], set[str]]:
    """Collect existing ``article_id``s, canonical URLs, and ``media::title`` keys from disk."""
    ids: set[str] = set()
    urls: set[str] = set()
    titles: set[str] = set()
    if not output_dir.exists():
        return ids, urls, titles

    for child in output_dir.iterdir():
        if not child.is_dir() or child.name in _IGNORED_OUTPUT_DIRS:
            continue
        for md_path in child.rglob("*.md"):
            m = re.search(r"_([0-9a-f]{16})\.md$", md_path.name)
            if m:
                ids.add(m.group(1))
            try:
                head = md_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            normalized = head.replace("\r\n", "\n").replace("\r", "\n")
            if not normalized.startswith("---\n"):
                continue
            end_idx = normalized.find("\n---\n", 4)
            if end_idx == -1:
                continue
            try:
                meta = yaml.safe_load(normalized[4:end_idx])
            except yaml.YAMLError:
                continue
            if not isinstance(meta, dict):
                continue
            art_id = meta.get("article_id")
            if isinstance(art_id, str) and art_id:
                ids.add(art_id)
            raw_url = meta.get("url")
            if isinstance(raw_url, str) and raw_url.strip():
                urls.add(canonicalize_url(raw_url))
            media = meta.get("media")
            title = meta.get("title")
            if isinstance(media, str) and isinstance(title, str):
                tkey = _normalize_title_key(media, title)
                if tkey:
                    titles.add(tkey)
    return ids, urls, titles


def scan_existing_article_ids(output_dir: Path) -> set[str]:
    """Collect existing ``article_id`` suffixes from saved Markdown files on disk."""
    ids, _, _ = scan_existing_articles_state(output_dir)
    return ids


def _extract_url_date(url: str) -> date | None:
    """Extract an embedded publication date from an article URL path, if present."""
    path = urlparse(url).path
    patterns = (
        r"/(\d{4})[/-](\d{2})[/-](\d{2})/",
        r"/noticias/(\d{4})(\d{2})(\d{2})/",
        r"[-_](\d{4})(\d{2})(\d{2})(?:\d{6}|[0-9a-f]{10,})(?:-nt|\.)",
        r"/(\d{4})(\d{2})(\d{2})/",
    )
    for pat in patterns:
        m = re.search(pat, path)
        if m:
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                continue
    return None


def _parse_published_local_date(published_at: Any, tz: ZoneInfo) -> date | None:
    """Parse ``published_at`` into a local calendar date in ``tz``."""
    if not published_at:
        return None
    raw = str(published_at).strip()
    if not raw:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return dt.astimezone(tz).date()
        return dt.date()
    except ValueError:
        m = re.match(r"^(\d{4}-\d{2}-\d{2})", raw)
        if m:
            try:
                return date.fromisoformat(m.group(1))
            except ValueError:
                return None
    return None


class _DomainRateLimiter:
    """Thread-safe per-media pacing to avoid bursting the same domain concurrently."""

    def __init__(self, delay_scale: float = 1.0) -> None:
        self._delay_scale = max(0.0, delay_scale)
        self._lock = threading.Lock()
        self._next_allowed: dict[str, float] = {}

    def wait(self, key: str, min_delay_seconds: float) -> None:
        delay = min_delay_seconds * self._delay_scale
        if delay <= 0:
            return
        sleep_for = 0.0
        with self._lock:
            now = time.monotonic()
            ready_at = self._next_allowed.get(key, now)
            if ready_at > now:
                sleep_for = ready_at - now
            jitter = random.uniform(0.0, min(0.25, delay * 0.25))
            self._next_allowed[key] = max(now, ready_at) + delay + jitter
        if sleep_for > 0:
            time.sleep(sleep_for)


def _coerce_status_code(raw_status: Any) -> int:
    """Safely parse ``metadata.statusCode`` into an HTTP integer status."""
    if isinstance(raw_status, bool) or raw_status is None:
        return 200
    if isinstance(raw_status, (int, float)):
        return int(raw_status)
    if isinstance(raw_status, str) and raw_status.strip().isdigit():
        return int(raw_status.strip())
    return 200


def _is_transient_firecrawl_error(exc: FirecrawlError) -> bool:
    msg = str(exc).lower()
    return any(marker in msg for marker in _TRANSIENT_ERROR_MARKERS)


def _scrape_with_status_retry(
    client: FirecrawlClient,
    url: str,
    *,
    formats: list[str],
    only_main_content: bool,
    remove_base64_images: bool = True,
    include_tags: list[str] | None = None,
    exclude_tags: list[str] | None = None,
    wait_for: int | None = None,
    headers: dict[str, str] | None = None,
    retry_delays: tuple[float, ...] = (4.0, 10.0),
    rate_limiter: _DomainRateLimiter | None = None,
    rate_key: str | None = None,
    min_delay_seconds: float = 0.0,
) -> dict[str, Any]:
    """Scrape a URL, retrying transient target/Firecrawl errors and raising on >=400."""
    current_wait = wait_for
    current_mobile: bool | None = None
    current_include_tags = include_tags
    current_only_main = only_main_content
    last_status = 200

    for attempt in range(len(retry_delays) + 1):
        if rate_limiter is not None and rate_key:
            rate_limiter.wait(rate_key, min_delay_seconds)
        scrape_kwargs: dict[str, Any] = {
            "formats": formats,
            "only_main_content": current_only_main,
            "remove_base64_images": remove_base64_images,
            "include_tags": current_include_tags,
            "exclude_tags": exclude_tags,
            "wait_for": current_wait,
        }
        if headers:
            scrape_kwargs["headers"] = headers
        if current_mobile is not None:
            scrape_kwargs["mobile"] = current_mobile

        try:
            data = client.scrape(url, **scrape_kwargs)
        except FirecrawlError as exc:
            if not _is_transient_firecrawl_error(exc) or attempt >= len(retry_delays):
                raise
            delay = retry_delays[attempt]
            if delay > 0:
                time.sleep(delay + random.uniform(0.0, min(0.75, delay * 0.25)))
            current_wait = max(current_wait or 0, 2000)
            continue

        meta = data.get("metadata", {}) or {}
        last_status = _coerce_status_code(meta.get("statusCode"))
        if last_status < 400:
            return data
        if last_status not in _TRANSIENT_STATUS_CODES or attempt >= len(retry_delays):
            raise FirecrawlError(f"Target returned HTTP {last_status} for {url}")
        delay = retry_delays[attempt]
        if delay > 0:
            time.sleep(delay + random.uniform(0.0, min(0.75, delay * 0.25)))
        current_wait = max(current_wait or 0, 3000)
        if last_status == 403:
            # On 403 WAF blocks, rotate mobile UA and relax DOM filtering on subsequent attempts
            current_mobile = True
            if attempt >= 1:
                current_include_tags = None
                current_only_main = False

    raise FirecrawlError(f"Target returned HTTP {last_status} for {url}")


def discover_article_urls(
    client: FirecrawlClient,
    global_entries: list[tuple[str, str]],
    *,
    workers: int,
    include_all_sections: bool,
    logger: logging.Logger,
    rate_limiter: _DomainRateLimiter | None = None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, str]]]:
    """Discover and deduplicate editorial article URLs from global/section pages."""
    discovered: dict[str, dict[str, Any]] = {}
    discovery_errors: list[dict[str, str]] = []
    if not global_entries:
        return discovered, discovery_errors

    def _fetch_links(item: tuple[str, str]) -> tuple[str, str, list[str]]:
        media_key, g_url = item
        cfg = get_media_config(g_url)
        data = _scrape_with_status_retry(
            client,
            g_url,
            formats=["links"],
            only_main_content=False,
            wait_for=cfg.wait_for if cfg else None,
            headers=dict(cfg.headers) if cfg and cfg.headers else None,
            rate_limiter=rate_limiter,
            rate_key=media_key,
            min_delay_seconds=cfg.min_delay_seconds if cfg else 0.5,
        )
        return media_key, g_url, data.get("links", []) or []

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_fetch_links, entry): entry for entry in global_entries}
        for fut in as_completed(futures):
            media_key, g_url = futures[fut]
            try:
                _, _, links = fut.result()
            except Exception as exc:
                logger.warning("Discovery failed for [%s] %s: %s", media_key, g_url, exc)
                discovery_errors.append({"media": media_key, "url": g_url, "error": str(exc)})
                continue

            if not links:
                logger.warning("Discovery [%s] %s returned 0 raw links", media_key, g_url)
                discovery_errors.append(
                    {"media": media_key, "url": g_url, "error": "0 raw links returned"}
                )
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


def interleave_by_media(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Round-robin candidates across media outlets to avoid bursty per-domain requests."""
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in candidates:
        buckets[item["media"]].append(item)

    interleaved: list[dict[str, Any]] = []
    idx = 0
    while True:
        added = False
        for media_items in buckets.values():
            if idx < len(media_items):
                interleaved.append(media_items[idx])
                added = True
        if not added:
            break
        idx += 1
    return interleaved


def _article_date_folder(record: dict[str, Any], fallback_date: str) -> str:
    pub = record.get("published_at") or ""
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", str(pub))
    return m.group(1) if m else fallback_date


_NON_NEWS_TAG_EXCLUDES: frozenset[str] = frozenset(
    {
        "cine",
        "cultura",
        "deportes",
        "fútbol",
        "futbol",
        "gastronomía",
        "gastronomia",
        "horóscopo",
        "horoscopo",
        "lotería",
        "loteria",
        "música",
        "musica",
        "pasatiempos",
        "recetas",
        "televisión",
        "television",
        "toros",
        "viajes",
        "videojuegos",
        "viñetas",
        "vinetas",
    }
)


def _is_non_editorial_record(record: dict[str, Any]) -> bool:
    """Detect static webcams, promo roundups, and non-news culture/entertainment stubs."""
    img = str(record.get("image_url") or "")
    if "/CAMARAS_WEB/" in img:
        return True
    md = str(record.get("markdown") or "")
    if record.get("media") == "g24" and re.search(
        r"Cámara\s+(?:web\s+)?(?:móbil\s+|fixa\s+)?situada\b", md[:500], re.I
    ):
        return True
    title = str(record.get("title") or "").strip()
    if re.match(
        r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9 .-]{2,35}\s+\d+\s*-\s*\d+\s+[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9 .-]{2,35}$",
        title,
    ) and len(md.split()) < 60:
        return True
    sec_lower = (record.get("section") or "").strip().lower()
    if sec_lower in DEFAULT_EXCLUDED_SECTIONS:
        return True
    if sec_lower in ("", "noticias", "actualidad") and record.get("topic") == "actualidad":
        tags_lower = {str(t).strip().lower() for t in (record.get("tags") or []) if t}
        if tags_lower & _NON_NEWS_TAG_EXCLUDES:
            return True
    return False


def _write_markdown_article(output_dir: Path, record: dict[str, Any], fallback_date: str) -> Path:
    date_folder = _article_date_folder(record, fallback_date)
    media_dir = output_dir / record["media"] / date_folder
    media_dir.mkdir(parents=True, exist_ok=True)
    slug = make_article_slug(record)
    md_path = media_dir / f"{slug}_{record['article_id']}.md"
    tmp_path = media_dir / f".{slug}_{record['article_id']}.tmp"
    tmp_path.write_text(format_article_markdown(record), encoding="utf-8")
    tmp_path.replace(md_path)
    return md_path


def _persist_run_state(
    *,
    seen_path: Path,
    state_path: Path,
    seen_urls: set[str],
    seen_article_ids: set[str],
    seen_media_titles: set[str],
    state: dict[str, Any],
    run_dt: datetime,
    initial_backfill_done: bool,
) -> None:
    """Persist seen URLs and scraper state atomically."""
    save_seen_urls(seen_path, seen_urls)
    save_scraper_state(
        state_path,
        {
            "initial_backfill_done": initial_backfill_done,
            "first_run_at": state.get("first_run_at") or run_dt.isoformat(),
            "last_run_at": run_dt.isoformat(),
            "seen_article_ids": sorted(seen_article_ids),
            "seen_media_titles": sorted(seen_media_titles),
        },
    )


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
    today_only: bool | None = None,
    dry_run: bool = False,
    firecrawl_url: str | None = None,
    domain_delay_scale: float = 1.0,
    logger: logging.Logger | None = None,
) -> dict[str, Any]:
    """Execute one complete discovery + scrape cycle and persist Markdown/JSONL results."""
    log = logger or setup_logging(logs_dir)
    workers = max(1, workers)
    t_start = time.monotonic()
    run_tz = ZoneInfo(tz_name)
    run_dt = datetime.now(run_tz)
    today_date = run_dt.date()
    fallback_date = run_dt.strftime("%Y-%m-%d")

    client = FirecrawlClient(base_url=firecrawl_url)
    if not client.healthcheck():
        raise FirecrawlError(
            f"Firecrawl is unreachable at {client.base_url}. Run 'docker compose up -d' first."
        )

    rate_limiter = _DomainRateLimiter(delay_scale=domain_delay_scale)

    seen_path = output_dir / SEEN_URLS_FILENAME
    state_path = output_dir / STATE_FILENAME
    seen_urls = load_seen_urls(seen_path) if use_dedup else set()
    state = load_scraper_state(state_path, seen_urls)

    if use_dedup:
        disk_ids, disk_urls, disk_titles = scan_existing_articles_state(output_dir)
        if not seen_path.exists() or not seen_urls:
            seen_urls |= disk_urls
        seen_article_ids: set[str] = set(state.get("seen_article_ids", [])) | disk_ids
        seen_media_titles: set[str] = set(state.get("seen_media_titles", []))
        if not state_path.exists() or not seen_media_titles:
            seen_media_titles |= disk_titles
        if not state_path.exists() and (seen_urls or disk_ids):
            state["initial_backfill_done"] = True
    else:
        seen_article_ids = set()
        seen_media_titles = set()

    is_initial_run = not state["initial_backfill_done"]
    effective_today_only = (not is_initial_run) if today_only is None else today_only

    global_entries = load_global_urls(
        urls_file, selected_media=selected_media, logger=log
    )
    log.info(
        "Starting scrape run (%d global URLs, workers=%d, initial_run=%s, today_only=%s)",
        len(global_entries),
        workers,
        is_initial_run,
        effective_today_only,
    )

    discovered, discovery_errors = discover_article_urls(
        client,
        global_entries,
        workers=workers,
        include_all_sections=include_all_sections,
        logger=log,
        rate_limiter=rate_limiter,
    )

    skipped_prefilter_old = 0
    prefiltered_old_urls: set[str] = set()
    pending: list[dict[str, Any]] = []
    min_prefilter_date = today_date - timedelta(days=2)

    for url, info in discovered.items():
        if use_dedup:
            url_article_id = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
            if url in seen_urls or url_article_id in seen_article_ids:
                continue
        if effective_today_only:
            url_date = _extract_url_date(url)
            if url_date is not None and url_date < min_prefilter_date:
                skipped_prefilter_old += 1
                prefiltered_old_urls.add(url)
                continue
        pending.append(info)

    pending = interleave_by_media(apply_per_media_limit(pending, limit_per_media))

    by_media_discovered: dict[str, int] = defaultdict(int)
    for info in discovered.values():
        by_media_discovered[info["media"]] += 1

    by_media_pending: dict[str, int] = defaultdict(int)
    for info in pending:
        by_media_pending[info["media"]] += 1

    log.info(
        "Discovery summary: %d unique articles found, %d prefiltered_old, %d queued to scrape. By media: %s",
        len(discovered),
        skipped_prefilter_old,
        len(pending),
        dict(sorted(by_media_pending.items())),
    )

    if dry_run:
        return {
            "dry_run": True,
            "initial_run": is_initial_run,
            "today_only": effective_today_only,
            "discovered_total": len(discovered),
            "skipped_prefilter_old": skipped_prefilter_old,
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
    skipped_old_date = 0
    skipped_duplicate = 0
    scrape_errors: list[dict[str, str]] = []
    newly_seen: set[str] = set(prefiltered_old_urls)
    written_md_files: list[str] = []
    completed_normally = False

    def _scrape_one(info: dict[str, Any]) -> dict[str, Any]:
        cfg = get_media_config(info["url"])
        data = _scrape_with_status_retry(
            client,
            info["url"],
            formats=["markdown"],
            only_main_content=cfg.only_main_content if cfg else True,
            remove_base64_images=True,
            include_tags=list(cfg.include_tags) if cfg and cfg.include_tags else None,
            exclude_tags=list(cfg.exclude_tags) if cfg and cfg.exclude_tags else None,
            wait_for=cfg.wait_for if cfg else None,
            headers=dict(cfg.headers) if cfg and cfg.headers else None,
            rate_limiter=rate_limiter,
            rate_key=info["media"],
            min_delay_seconds=cfg.min_delay_seconds if cfg else 0.5,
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
    processed_since_checkpoint = 0
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_scrape_one, item): item for item in pending}
            for fut in as_completed(futures):
                item = futures[fut]
                processed_since_checkpoint += 1
                try:
                    record = fut.result()
                    if not record["title"]:
                        raise FirecrawlError("Empty article title returned")
                    if not record["markdown"]:
                        raise FirecrawlError("Empty markdown body returned")

                    # Post-check metadata section, webcam pages, and generic-section entertainment
                    if not include_all_sections and _is_non_editorial_record(record):
                        skipped_offtopic += 1
                        newly_seen.add(item["url"])
                        newly_seen.add(record["url"])
                        continue

                    if selected_topics and record["topic"] not in selected_topics:
                        skipped_offtopic += 1
                        continue

                    if effective_today_only:
                        pub_date = _parse_published_local_date(record.get("published_at"), run_tz)
                        if pub_date is None:
                            pub_date = _extract_url_date(record["url"]) or _extract_url_date(
                                item["url"]
                            )
                        if pub_date != today_date:
                            skipped_old_date += 1
                            if pub_date is not None and pub_date < today_date:
                                newly_seen.add(item["url"])
                                newly_seen.add(record["url"])
                            continue

                    title_key = _normalize_title_key(record["media"], record.get("title"))
                    if use_dedup and (
                        record["url"] in seen_urls
                        or record["url"] in newly_seen
                        or record["article_id"] in seen_article_ids
                        or (title_key and title_key in seen_media_titles)
                    ):
                        skipped_duplicate += 1
                        newly_seen.add(item["url"])
                        newly_seen.add(record["url"])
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
                    seen_article_ids.add(record["article_id"])
                    if title_key:
                        seen_media_titles.add(title_key)
                except Exception as exc:
                    log.warning("Article scrape failed [%s] %s: %s", item["media"], item["url"], exc)
                    scrape_errors.append(
                        {"media": item["media"], "url": item["url"], "error": str(exc)}
                    )
                finally:
                    if use_dedup and processed_since_checkpoint >= _CHECKPOINT_INTERVAL:
                        processed_since_checkpoint = 0
                        _persist_run_state(
                            seen_path=seen_path,
                            state_path=state_path,
                            seen_urls=seen_urls | newly_seen,
                            seen_article_ids=seen_article_ids,
                            seen_media_titles=seen_media_titles,
                            state=state,
                            run_dt=run_dt,
                            initial_backfill_done=bool(state.get("initial_backfill_done")),
                        )
        completed_normally = True
    finally:
        if jsonl_handle is not None:
            jsonl_handle.close()

        if use_dedup:
            _persist_run_state(
                seen_path=seen_path,
                state_path=state_path,
                seen_urls=seen_urls | newly_seen,
                seen_article_ids=seen_article_ids,
                seen_media_titles=seen_media_titles,
                state=state,
                run_dt=run_dt,
                initial_backfill_done=completed_normally
                or bool(state.get("initial_backfill_done")),
            )

        scraped_by_media: dict[str, int] = defaultdict(int)
        scraped_by_topic: dict[str, int] = defaultdict(int)
        for rec in saved_articles:
            scraped_by_media[rec["media"]] += 1
            scraped_by_topic[rec["topic"]] += 1

        elapsed = round(time.monotonic() - t_start, 2)
        summary = {
            "completed": completed_normally,
            "run_started_at": run_dt.isoformat(),
            "duration_seconds": elapsed,
            "initial_run": is_initial_run,
            "today_only": effective_today_only,
            "output_format": output_format,
            "global_urls_total": len(global_entries),
            "discovered_unique": len(discovered),
            "skipped_prefilter_old": skipped_prefilter_old,
            "queued_to_scrape": len(pending),
            "saved_ok": len(saved_articles),
            "skipped_offtopic": skipped_offtopic,
            "skipped_old_date": skipped_old_date,
            "skipped_duplicate": skipped_duplicate,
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
        tmp_summary = summary_path.with_suffix(".tmp")
        tmp_summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_summary.replace(summary_path)

    summary["written_md_files"] = written_md_files

    log.info(
        "Run finished in %.2fs: saved %d/%d articles (offtopic=%d, old_date=%d, dup=%d, errors=%d) -> %s",
        elapsed,
        len(saved_articles),
        len(pending),
        skipped_offtopic,
        skipped_old_date,
        skipped_duplicate,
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
    date_group = parser.add_mutually_exclusive_group()
    date_group.add_argument(
        "--today-only",
        dest="today_only",
        action="store_true",
        default=None,
        help="Force filtering to articles published today (default after the initial run).",
    )
    date_group.add_argument(
        "--all-dates",
        dest="today_only",
        action="store_false",
        help="Force accepting articles from any visible date (default on the very first run).",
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
        today_only=args.today_only,
        dry_run=args.dry_run,
        firecrawl_url=args.firecrawl_url,
        logger=logger,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
