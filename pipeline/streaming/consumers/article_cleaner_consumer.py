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

from pydantic import ValidationError

from pipeline.processing.clean_markdown import (
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    _load_existing_cleaned_keys,
    _split_frontmatter,
    clean_article_file,
)
from pipeline.streaming.config import (
    CONSUMER_GROUP_CLEANER,
    TOPIC_CLEANED_ARTICLES,
    TOPIC_DLQ_ARTICLES,
    TOPIC_RAW_ARTICLES,
    build_consumer,
    build_producer,
    ensure_topics,
    produce_batch_confirmed,
)
from pipeline.streaming.schemas import (
    SCHEMA_VERSION,
    CleanedArticleEvent,
    DeadLetterEvent,
    RawArticleEvent,
    compute_url_hash,
)

logger = logging.getLogger("egia.consumer")


def _resolve_paths(
    event: RawArticleEvent | dict[str, Any], input_dir: Path, output_dir: Path
) -> tuple[Path, Path]:
    """Resolve source and destination paths portable across host and Docker mounts."""
    data = event.model_dump() if isinstance(event, RawArticleEvent) else event
    rel_raw = data.get("relative_path")
    if rel_raw:
        src = input_dir / str(rel_raw)
        if src.exists():
            return src, output_dir / str(rel_raw)

    raw_path = Path(str(data.get("raw_path") or ""))
    try:
        rel = raw_path.relative_to(input_dir)
    except ValueError:
        rel = Path(raw_path.name)
    return raw_path, output_dir / rel


def _safe_raw_payload(raw_bytes: bytes | str | None, limit: int = 4096) -> str:
    if raw_bytes is None:
        return ""
    if isinstance(raw_bytes, bytes):
        text = raw_bytes.decode("utf-8", errors="replace")
    else:
        text = str(raw_bytes)
    return text[:limit]


def _existing_cleaned_outputs(dst_path: Path) -> list[Path]:
    """Return existing cleaned Markdown output path(s) corresponding to ``dst_path``."""
    found: list[Path] = []
    if dst_path.exists():
        found.append(dst_path)
    if dst_path.parent.exists():
        found.extend(sorted(dst_path.parent.glob(f"{dst_path.stem}__*.md")))
    return found


def _build_cleaned_records(
    *,
    out_paths: list[Path],
    output_dir: Path,
    cleaned_topic: str,
    event: RawArticleEvent,
    media: str,
    word_count_fallback: int,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for out_p in out_paths:
        rel_out = str(out_p.relative_to(output_dir))
        meta: dict[str, Any] = {}
        body = ""
        try:
            meta, body = _split_frontmatter(out_p.read_text(encoding="utf-8"))
        except OSError:
            pass
        wc = int(meta.get("word_count") or word_count_fallback or len(body.split()))
        article_id = str(meta.get("article_id") or event.article_id or "")
        url = str(meta.get("url") or event.url or "")
        url_hash = event.url_hash or compute_url_hash(url, fallback=article_id or rel_out)
        cleaned_event = CleanedArticleEvent(
            schema_version=SCHEMA_VERSION,
            cleaned_at=str(meta.get("cleaned_at") or datetime.now(timezone.utc).isoformat()),
            article_id=article_id,
            url_hash=url_hash,
            media=str(meta.get("media") or media),
            topic=str(meta.get("topic") or event.topic),
            title=str(meta.get("title") or event.title),
            url=url,
            published_at=meta.get("published_at") or event.published_at,
            word_count=wc,
            relative_path=rel_out,
            cleaned_path=str(out_p),
        )
        key_text = url_hash or article_id or out_p.name
        records.append(
            {
                "topic": cleaned_topic,
                "key": key_text.encode("utf-8"),
                "value": cleaned_event.model_dump_json().encode("utf-8"),
            }
        )
    return records


def _send_to_dlq(
    producer: Any,
    msg: Any,
    exc: Exception,
    *,
    dlq_topic: str,
    attempts: int,
) -> bool:
    """Publish a failed message to the Dead Letter Queue and confirm delivery."""
    failed_at = datetime.now(timezone.utc).isoformat()
    src_topic = msg.topic() if hasattr(msg, "topic") and callable(msg.topic) else TOPIC_RAW_ARTICLES
    src_partition = int(msg.partition()) if hasattr(msg, "partition") and callable(msg.partition) else -1
    src_offset = int(msg.offset()) if hasattr(msg, "offset") and callable(msg.offset) else -1
    raw_value = msg.value() if hasattr(msg, "value") and callable(msg.value) else None

    dlq_event = DeadLetterEvent(
        schema_version=SCHEMA_VERSION,
        failed_at=failed_at,
        source_topic=str(src_topic),
        source_partition=src_partition,
        source_offset=src_offset,
        error_type=type(exc).__name__,
        error_message=str(exc)[:1000] or type(exc).__name__,
        attempts=max(1, attempts),
        raw_payload=_safe_raw_payload(raw_value),
    )
    headers = [
        ("error", dlq_event.error_message.encode("utf-8")),
        ("error_type", dlq_event.error_type.encode("utf-8")),
        ("topic", dlq_event.source_topic.encode("utf-8")),
        ("partition", str(src_partition).encode("utf-8")),
        ("offset", str(src_offset).encode("utf-8")),
        ("timestamp", failed_at.encode("utf-8")),
        ("schema_version", SCHEMA_VERSION.encode("utf-8")),
        ("attempts", str(dlq_event.attempts).encode("utf-8")),
    ]
    raw_key = msg.key() if hasattr(msg, "key") and callable(msg.key) else None
    key_bytes = (
        bytes(raw_key)
        if isinstance(raw_key, (bytes, bytearray))
        else f"{src_topic}:{src_partition}:{src_offset}".encode("utf-8")
    )
    try:
        dlq_errors = produce_batch_confirmed(
            producer,
            [
                {
                    "topic": dlq_topic,
                    "key": key_bytes,
                    "value": dlq_event.model_dump_json().encode("utf-8"),
                    "headers": headers,
                }
            ],
            flush_timeout=15.0,
        )
        return len(dlq_errors) == 0
    except Exception as dlq_exc:
        logger.exception("Failed delivering message to DLQ %s: %s", dlq_topic, dlq_exc)
        return False


def consume_and_clean(
    *,
    input_dir: Path = DEFAULT_INPUT_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    raw_topic: str = TOPIC_RAW_ARTICLES,
    cleaned_topic: str = TOPIC_CLEANED_ARTICLES,
    dlq_topic: str = TOPIC_DLQ_ARTICLES,
    group_id: str = CONSUMER_GROUP_CLEANER,
    bootstrap_servers: str | None = None,
    min_words: int = 25,
    max_messages: int | None = None,
    idle_exit_seconds: float | None = None,
    poll_timeout: float = 1.0,
    max_retries: int = 2,
    retry_backoff_seconds: float = 0.2,
) -> dict[str, Any]:
    """Consume ``raw.articles``, clean Markdown, publish ``cleaned.articles``, and commit only after confirmed delivery."""
    ensure_topics([raw_topic, cleaned_topic, dlq_topic], bootstrap_servers=bootstrap_servers)
    consumer = build_consumer([raw_topic], group_id=group_id, bootstrap_servers=bootstrap_servers)
    producer = build_producer(bootstrap_servers=bootstrap_servers)

    seen_ids, seen_titles, seen_hashes = _load_existing_cleaned_keys(output_dir)

    running = True

    def _stop(_signum: int, _frame: Any) -> None:
        nonlocal running
        running = False

    try:
        signal.signal(signal.SIGINT, _stop)
        signal.signal(signal.SIGTERM, _stop)
    except ValueError:
        # signal.signal only works in the main interpreter thread
        pass

    processed = 0
    cleaned_ok = 0
    skipped = 0
    dlq_sent = 0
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
                raw_bytes = msg.value()
                if not isinstance(raw_bytes, (bytes, bytearray)):
                    raise ValueError("Empty or non-bytes Kafka message payload")
                event = RawArticleEvent.model_validate_json(raw_bytes.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError, ValidationError, ValueError) as exc:
                logger.warning("Malformed raw event routed to DLQ %s: %s", dlq_topic, exc)
                if _send_to_dlq(producer, msg, exc, dlq_topic=dlq_topic, attempts=1):
                    dlq_sent += 1
                    consumer.commit(message=msg, asynchronous=False)
                else:
                    errors += 1
                continue

            src_path, dst_path = _resolve_paths(event, input_dir, output_dir)
            if not src_path.exists():
                logger.warning("Source Markdown missing for event: %s", src_path)
                skipped += 1
                consumer.commit(message=msg, asynchronous=False)
                continue

            preexisting_paths = _existing_cleaned_outputs(dst_path)
            if preexisting_paths:
                out_paths = preexisting_paths
                media_name = event.media or "unknown"
                word_count_val = 0
            else:
                clean_res: dict[str, Any] | None = None
                last_clean_exc: Exception | None = None
                attempts = max(1, max_retries + 1)
                seen_ids_snap = set(seen_ids)
                seen_titles_snap = set(seen_titles)
                seen_hashes_snap = set(seen_hashes)

                for attempt in range(1, attempts + 1):
                    try:
                        clean_res = clean_article_file(
                            src_path,
                            dst_path,
                            min_words=min_words,
                            seen_ids=seen_ids,
                            seen_titles=seen_titles,
                            seen_hashes=seen_hashes,
                        )
                        last_clean_exc = None
                        break
                    except Exception as exc:
                        last_clean_exc = exc
                        if attempt < attempts and retry_backoff_seconds > 0:
                            time.sleep(retry_backoff_seconds * attempt)

                if last_clean_exc is not None or clean_res is None:
                    exc_to_log = last_clean_exc or RuntimeError("Unknown cleaning failure")
                    logger.exception("Permanent cleaning error after %d attempt(s); sending to DLQ: %s", attempts, exc_to_log)
                    if _send_to_dlq(producer, msg, exc_to_log, dlq_topic=dlq_topic, attempts=attempts):
                        dlq_sent += 1
                        consumer.commit(message=msg, asynchronous=False)
                    else:
                        errors += 1
                    continue

                if clean_res["skipped_reason"]:
                    logger.info("Skipped [%s] %s (%s)", clean_res["media"], src_path.name, clean_res["skipped_reason"])
                    skipped += 1
                    consumer.commit(message=msg, asynchronous=False)
                    continue

                out_paths = [Path(p) for p in (clean_res.get("output_paths") or [clean_res["output_path"]])]
                media_name = clean_res["media"]
                word_count_val = int(clean_res["word_count"])

            records = _build_cleaned_records(
                out_paths=out_paths,
                output_dir=output_dir,
                cleaned_topic=cleaned_topic,
                event=event,
                media=media_name,
                word_count_fallback=word_count_val,
            )

            try:
                delivery_errors = produce_batch_confirmed(producer, records, flush_timeout=15.0)
            except Exception as exc:
                if not preexisting_paths:
                    for out_p in out_paths:
                        if out_p.exists():
                            out_p.unlink()
                    seen_ids.clear()
                    seen_ids.update(seen_ids_snap)
                    seen_titles.clear()
                    seen_titles.update(seen_titles_snap)
                    seen_hashes.clear()
                    seen_hashes.update(seen_hashes_snap)
                errors += 1
                logger.exception(
                    "Delivery to %s failed before commit (offset NOT committed so message will retry): %s",
                    cleaned_topic,
                    exc,
                )
                continue

            if delivery_errors:
                if not preexisting_paths:
                    for out_p in out_paths:
                        if out_p.exists():
                            out_p.unlink()
                    seen_ids.clear()
                    seen_ids.update(seen_ids_snap)
                    seen_titles.clear()
                    seen_titles.update(seen_titles_snap)
                    seen_hashes.clear()
                    seen_hashes.update(seen_hashes_snap)
                errors += 1
                logger.error(
                    "Delivery to %s was not confirmed (%s); offset NOT committed to prevent message loss.",
                    cleaned_topic,
                    delivery_errors[0],
                )
                continue

            cleaned_ok += len(out_paths)
            consumer.commit(message=msg, asynchronous=False)
            logger.info(
                "Cleaned [%s] %s (%d file(s)) -> %s (committed)",
                media_name,
                dst_path.name,
                len(out_paths),
                cleaned_topic,
            )
    finally:
        producer.flush(timeout=15)
        consumer.close()

    return {
        "consumed": processed,
        "cleaned_ok": cleaned_ok,
        "skipped": skipped,
        "dlq_sent": dlq_sent,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Kafka consumer that cleans scraped .md articles for RAG.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--raw-topic", default=TOPIC_RAW_ARTICLES)
    parser.add_argument("--cleaned-topic", default=TOPIC_CLEANED_ARTICLES)
    parser.add_argument("--dlq-topic", default=TOPIC_DLQ_ARTICLES)
    parser.add_argument("--group-id", default=CONSUMER_GROUP_CLEANER)
    parser.add_argument("--bootstrap-servers", default=None)
    parser.add_argument("--min-words", type=int, default=25)
    parser.add_argument("--max-messages", type=int, default=None)
    parser.add_argument("--max-retries", type=int, default=2)
    parser.add_argument("--retry-backoff-seconds", type=float, default=0.2)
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
        raw_topic=args.raw_topic,
        cleaned_topic=args.cleaned_topic,
        dlq_topic=args.dlq_topic,
        group_id=args.group_id,
        bootstrap_servers=args.bootstrap_servers,
        min_words=args.min_words,
        max_messages=args.max_messages,
        idle_exit_seconds=args.idle_exit_seconds,
        max_retries=args.max_retries,
        retry_backoff_seconds=args.retry_backoff_seconds,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
