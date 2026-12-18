"""Kafka producer that emits scraped raw Markdown article events to ``raw.articles``."""

from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.processing.clean_markdown import (
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    _split_frontmatter,
    discover_markdown_files,
)
from pipeline.streaming.config import (
    TOPIC_RAW_ARTICLES,
    build_producer,
    ensure_topics,
    produce_batch_confirmed,
)
from pipeline.streaming.schemas import SCHEMA_VERSION, RawArticleEvent, compute_url_hash

logger = logging.getLogger("egia.producer")


def build_raw_article_event(md_path: Path, input_dir: Path) -> dict[str, Any]:
    """Build and validate a versioned Kafka event payload from a scraped Markdown file."""
    raw_text = md_path.read_text(encoding="utf-8")
    meta, _ = _split_frontmatter(raw_text)
    try:
        rel_path = str(md_path.relative_to(input_dir))
    except ValueError:
        rel_path = md_path.name

    url = str(meta.get("url") or "")
    article_id = str(meta.get("article_id") or "")
    event = RawArticleEvent(
        schema_version=SCHEMA_VERSION,
        emitted_at=datetime.now(timezone.utc).isoformat(),
        article_id=article_id,
        url_hash=compute_url_hash(url, fallback=article_id or rel_path or str(md_path)),
        media=str(meta.get("media") or ""),
        topic=str(meta.get("topic") or ""),
        section=meta.get("section"),
        title=str(meta.get("title") or ""),
        url=url,
        published_at=meta.get("published_at"),
        raw_path=str(md_path),
        relative_path=rel_path,
    )
    return event.model_dump(mode="json")


def publish_raw_articles(
    paths: list[Path],
    *,
    input_dir: Path = DEFAULT_INPUT_DIR,
    topic: str = TOPIC_RAW_ARTICLES,
    bootstrap_servers: str | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    """Publish raw Markdown file events to Kafka topic ``raw.articles``."""
    if not paths:
        return {"topic": topic, "queued": 0, "published": 0, "errors_count": 0, "errors": []}

    ensure_topics([topic], bootstrap_servers=bootstrap_servers)
    producer = build_producer(bootstrap_servers=bootstrap_servers)

    errors: list[dict[str, str]] = []
    records: list[dict[str, Any]] = []

    for path in paths:
        if not path.exists():
            errors.append({"file": str(path), "error": "File does not exist"})
            continue
        event = build_raw_article_event(path, input_dir)
        key_text = str(event.get("url_hash") or event.get("article_id") or event["relative_path"])
        records.append(
            {
                "topic": topic,
                "key": key_text.encode("utf-8"),
                "value": json.dumps(event, ensure_ascii=False).encode("utf-8"),
            }
        )

    delivery_errors = produce_batch_confirmed(producer, records, flush_timeout=30.0)
    errors.extend(delivery_errors)
    published = max(0, len(records) - len(delivery_errors)) if not any("unflushed" in e.get("error", "") for e in delivery_errors) else 0

    if strict and errors:
        raise RuntimeError(f"Kafka raw publish failed with {len(errors)} error(s): {errors[:3]}")

    return {
        "topic": topic,
        "queued": len(paths),
        "published": published,
        "errors_count": len(errors),
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Publish raw .md articles to Kafka.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--cleaned-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--media", nargs="+", help="Optional media keys filter.")
    parser.add_argument(
        "--only-uncleaned",
        action="store_true",
        help="Publish only raw .md files that do not yet exist in --cleaned-dir.",
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--bootstrap-servers", default=None)
    args = parser.parse_args(argv)

    candidates = discover_markdown_files(
        args.input_dir,
        selected_media=set(args.media) if args.media else None,
    )
    if args.only_uncleaned:
        candidates = [
            p for p in candidates if not (args.cleaned_dir / p.relative_to(args.input_dir)).exists()
        ]
    if args.limit and args.limit > 0:
        candidates = candidates[: args.limit]

    summary = publish_raw_articles(
        candidates,
        input_dir=args.input_dir,
        bootstrap_servers=args.bootstrap_servers,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary.get("errors_count", 0) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
