"""Bounded Kafka consumer for ``cleaned.articles`` used by Prefect before Polars/DB loading."""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import time
from pathlib import Path
from typing import Any

from pipeline.processing.clean_markdown import DEFAULT_OUTPUT_DIR as DEFAULT_CLEANED_DIR
from pipeline.streaming.config import (
    TOPIC_CLEANED_ARTICLES,
    build_consumer,
    ensure_topics,
)

CONSUMER_GROUP_POLARS = os.getenv("KAFKA_POLARS_GROUP", "egia-polars-loader")

logger = logging.getLogger("egia.cleaned_consumer")


def _resolve_cleaned_path(event: dict[str, Any], cleaned_dir: Path) -> Path:
    rel = event.get("relative_path")
    if rel:
        candidate = cleaned_dir / str(rel)
        if candidate.exists():
            return candidate
    cleaned_path = Path(str(event.get("cleaned_path") or ""))
    if cleaned_path.exists():
        return cleaned_path
    if rel:
        return cleaned_dir / str(rel)
    return cleaned_path


def consume_cleaned_articles(
    *,
    cleaned_dir: Path = DEFAULT_CLEANED_DIR,
    cleaned_topic: str = TOPIC_CLEANED_ARTICLES,
    group_id: str = CONSUMER_GROUP_POLARS,
    bootstrap_servers: str | None = None,
    max_messages: int | None = None,
    idle_exit_seconds: float | None = 10.0,
    poll_timeout: float = 1.0,
) -> dict[str, Any]:
    """Consume ``cleaned.articles`` events in a bounded batch and verify cleaned files on disk."""
    ensure_topics([cleaned_topic], bootstrap_servers=bootstrap_servers)
    consumer = build_consumer([cleaned_topic], group_id=group_id, bootstrap_servers=bootstrap_servers)

    running = True

    def _stop(_signum: int, _frame: Any) -> None:
        nonlocal running
        running = False

    try:
        signal.signal(signal.SIGINT, _stop)
        signal.signal(signal.SIGTERM, _stop)
    except ValueError:
        pass

    consumed = 0
    valid_articles = 0
    missing_files = 0
    errors = 0
    cleaned_paths: list[str] = []
    last_message_at = time.monotonic()

    try:
        while running:
            if max_messages is not None and consumed >= max_messages:
                break

            msg = consumer.poll(timeout=poll_timeout)
            if msg is None:
                if idle_exit_seconds is not None and (time.monotonic() - last_message_at) >= idle_exit_seconds:
                    break
                continue

            if msg.error():
                logger.warning("Kafka consumer error on %s: %s", cleaned_topic, msg.error())
                continue

            last_message_at = time.monotonic()
            consumed += 1

            try:
                raw_val = msg.value()
                if not isinstance(raw_val, (bytes, bytearray)):
                    raise ValueError("Empty cleaned.articles payload")
                event = json.loads(raw_val.decode("utf-8"))
                resolved = _resolve_cleaned_path(event, cleaned_dir)
                if resolved.exists():
                    valid_articles += 1
                    cleaned_paths.append(str(resolved))
                else:
                    missing_files += 1
                    logger.warning("Cleaned file referenced in Kafka not found on disk: %s", resolved)
                consumer.commit(message=msg, asynchronous=False)
            except Exception as exc:
                errors += 1
                logger.exception("Failed handling cleaned.articles event: %s", exc)
    finally:
        consumer.close()

    return {
        "topic": cleaned_topic,
        "consumed": consumed,
        "valid_articles": valid_articles,
        "missing_files": missing_files,
        "errors": errors,
        "cleaned_paths": cleaned_paths,
    }


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Bounded consumer for cleaned.articles.")
    parser.add_argument("--cleaned-dir", type=Path, default=DEFAULT_CLEANED_DIR)
    parser.add_argument("--cleaned-topic", default=TOPIC_CLEANED_ARTICLES)
    parser.add_argument("--group-id", default=CONSUMER_GROUP_POLARS)
    parser.add_argument("--bootstrap-servers", default=None)
    parser.add_argument("--max-messages", type=int, default=None)
    parser.add_argument("--idle-exit-seconds", type=float, default=10.0)
    args = parser.parse_args(argv)

    summary = consume_cleaned_articles(
        cleaned_dir=args.cleaned_dir,
        cleaned_topic=args.cleaned_topic,
        group_id=args.group_id,
        bootstrap_servers=args.bootstrap_servers,
        max_messages=args.max_messages,
        idle_exit_seconds=args.idle_exit_seconds,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
