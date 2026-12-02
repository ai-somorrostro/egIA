"""Kafka consumer that cleans raw ``.md`` articles for RAG and emits ``cleaned.articles``."""

from __future__ import annotations

import argparse
import json
import logging
import signal
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.processing.clean_markdown import (
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    _load_existing_cleaned_keys,
    clean_article_file,
)
from pipeline.streaming.config import (
    CONSUMER_GROUP_CLEANER,
    TOPIC_CLEANED_ARTICLES,
    TOPIC_RAW_ARTICLES,
    build_consumer,
    build_producer,
    ensure_topics,
)

logger = logging.getLogger("egia.consumer")


def _resolve_paths(
    event: dict[str, Any], input_dir: Path, output_dir: Path
) -> tuple[Path, Path]:
    """Resolve source and destination paths portable across host and Docker mounts."""
    rel_raw = event.get("relative_path")
    if rel_raw:
        src = input_dir / str(rel_raw)
        if src.exists():
            return src, output_dir / str(rel_raw)

    raw_path = Path(str(event.get("raw_path") or ""))
    try:
        rel = raw_path.relative_to(input_dir)
    except ValueError:
        rel = Path(raw_path.name)
    return raw_path, output_dir / rel


def consume_and_clean(
    *,
    input_dir: Path = DEFAULT_INPUT_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    raw_topic: str = TOPIC_RAW_ARTICLES,
    cleaned_topic: str = TOPIC_CLEANED_ARTICLES,
    group_id: str = CONSUMER_GROUP_CLEANER,
    bootstrap_servers: str | None = None,
    min_words: int = 25,
    max_messages: int | None = None,
    idle_exit_seconds: float | None = None,
    poll_timeout: float = 1.0,
) -> dict[str, Any]:
    """Consume ``raw.articles`` events, clean Markdown files, and publish ``cleaned.articles``."""
    ensure_topics([raw_topic, cleaned_topic], bootstrap_servers=bootstrap_servers)
    consumer = build_consumer([raw_topic], group_id=group_id, bootstrap_servers=bootstrap_servers)
    producer = build_producer(bootstrap_servers=bootstrap_servers)

    seen_ids, seen_titles, seen_hashes = _load_existing_cleaned_keys(output_dir)

    running = True

    def _stop(_signum: int, _frame: Any) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    processed = 0
    cleaned_ok = 0
    skipped = 0
    errors = 0
    last_message_at = time.monotonic()

    try:
        while running:
            if max_messages is not None and processed >= max_messages:
                break

            msg = consumer.poll(timeout=poll_timeout)
            if msg is None:
                if idle_exit_seconds is not None and (time.monotonic() - last_message_at) >= idle_exit_seconds:
                    break
                continue

            if msg.error():
                logger.warning("Kafka consumer error: %s", msg.error())
                continue

            last_message_at = time.monotonic()
            processed += 1

            try:
                event = json.loads(msg.value().decode("utf-8"))
                src_path, dst_path = _resolve_paths(event, input_dir, output_dir)
                if not src_path.exists():
                    logger.warning("Source Markdown missing for event: %s", src_path)
                    skipped += 1
                    consumer.commit(message=msg, asynchronous=False)
                    continue

                res = clean_article_file(
                    src_path,
                    dst_path,
                    min_words=min_words,
                    seen_ids=seen_ids,
                    seen_titles=seen_titles,
                    seen_hashes=seen_hashes,
                )
                if res["skipped_reason"]:
                    logger.info("Skipped [%s] %s (%s)", res["media"], src_path.name, res["skipped_reason"])
                    skipped += 1
                else:
                    out_paths = [Path(p) for p in (res.get("output_paths") or [res["output_path"]])]
                    for out_p in out_paths:
                        cleaned_ok += 1
                        cleaned_event = {
                            "event_type": "article_cleaned",
                            "cleaned_at": datetime.now(timezone.utc).isoformat(),
                            "article_id": event.get("article_id") or "",
                            "media": res["media"],
                            "topic": event.get("topic") or "",
                            "title": event.get("title") or "",
                            "url": event.get("url") or "",
                            "published_at": event.get("published_at"),
                            "word_count": res["word_count"],
                            "relative_path": str(out_p.relative_to(output_dir)),
                            "cleaned_path": str(out_p),
                        }
                        producer.produce(
                            cleaned_topic,
                            key=str(cleaned_event["article_id"] or out_p.name).encode("utf-8"),
                            value=json.dumps(cleaned_event, ensure_ascii=False).encode("utf-8"),
                        )
                    producer.poll(0)
                    logger.info(
                        "Cleaned [%s] %s (%d file(s), %d words) -> %s",
                        res["media"],
                        dst_path.name,
                        len(out_paths),
                        res["word_count"],
                        cleaned_topic,
                    )

                consumer.commit(message=msg, asynchronous=False)
            except Exception as exc:
                errors += 1
                logger.exception("Failed processing Kafka message: %s", exc)
    finally:
        producer.flush(timeout=15)
        consumer.close()

    return {
        "consumed": processed,
        "cleaned_ok": cleaned_ok,
        "skipped": skipped,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Kafka consumer that cleans scraped .md articles for RAG.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--group-id", default=CONSUMER_GROUP_CLEANER)
    parser.add_argument("--bootstrap-servers", default=None)
    parser.add_argument("--min-words", type=int, default=25)
    parser.add_argument("--max-messages", type=int, default=None)
    parser.add_argument(
        "--idle-exit-seconds",
        type=float,
        default=None,
        help="Exit cleanly if no message arrives for N seconds (useful for batch/tests).",
    )
    args = parser.parse_args(argv)

    summary = consume_and_clean(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        group_id=args.group_id,
        bootstrap_servers=args.bootstrap_servers,
        min_words=args.min_words,
        max_messages=args.max_messages,
        idle_exit_seconds=args.idle_exit_seconds,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
