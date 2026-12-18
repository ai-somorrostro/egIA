"""Unit tests for Kafka reliable delivery, manual commits after confirmation, schema validation, and DLQ."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from pipeline.streaming.consumers.article_cleaner_consumer import consume_and_clean
from pipeline.streaming.producers.raw_article_producer import (
    build_raw_article_event,
    publish_raw_articles,
)
from pipeline.streaming.schemas import SCHEMA_VERSION, CleanedArticleEvent, DeadLetterEvent, RawArticleEvent


class _FakeMessage:
    def __init__(
        self,
        *,
        topic: str = "raw.articles",
        partition: int = 0,
        offset: int = 0,
        key: bytes | None = None,
        value: bytes | None = None,
        error: Any = None,
    ) -> None:
        self._topic = topic
        self._partition = partition
        self._offset = offset
        self._key = key
        self._value = value
        self._error = error

    def topic(self) -> str:
        return self._topic

    def partition(self) -> int:
        return self._partition

    def offset(self) -> int:
        return self._offset

    def key(self) -> bytes | None:
        return self._key

    def value(self) -> bytes | None:
        return self._value

    def error(self) -> Any:
        return self._error


class _FakeBrokerQueue:
    """In-memory Kafka topic queue tracking uncommitted offsets and redeliveries."""

    def __init__(self, messages: list[_FakeMessage]) -> None:
        self.messages = list(messages)
        self.next_index = 0
        self.committed_offsets: list[int] = []
        self.events_log: list[str] = []

    def reset_to_uncommitted(self) -> None:
        if not self.committed_offsets:
            self.next_index = 0
        else:
            last_committed = max(self.committed_offsets)
            self.next_index = last_committed + 1


class _FakeConsumer:
    def __init__(self, queue: _FakeBrokerQueue) -> None:
        self.queue = queue
        self.closed = False

    def poll(self, timeout: float = 1.0) -> _FakeMessage | None:
        if self.queue.next_index >= len(self.queue.messages):
            return None
        msg = self.queue.messages[self.queue.next_index]
        self.queue.next_index += 1
        self.queue.events_log.append(f"poll:{msg.offset()}")
        return msg

    def commit(self, message: _FakeMessage, asynchronous: bool = False) -> None:
        self.queue.committed_offsets.append(message.offset())
        self.queue.events_log.append(f"commit:{message.offset()}")

    def close(self) -> None:
        self.closed = True


class _FakeProducer:
    def __init__(
        self,
        queue: _FakeBrokerQueue | None = None,
        *,
        fail_topics: set[str] | None = None,
        unflushed_count: int = 0,
    ) -> None:
        self.queue = queue
        self.fail_topics = fail_topics or set()
        self.unflushed_count = unflushed_count
        self.pending: list[tuple[str, dict[str, Any]]] = []
        self.delivered: list[dict[str, Any]] = []

    def produce(
        self,
        topic: str,
        *,
        key: bytes | None = None,
        value: bytes | None = None,
        headers: Any = None,
        on_delivery: Any = None,
        callback: Any = None,
    ) -> None:
        cb = on_delivery or callback
        record = {"topic": topic, "key": key, "value": value, "headers": headers, "callback": cb}
        self.pending.append((topic, record))
        if self.queue is not None:
            self.queue.events_log.append(f"produce:{topic}")

    def poll(self, timeout: float = 0.0) -> int:
        return 0

    def flush(self, timeout: float = 15.0) -> int:
        if self.queue is not None:
            self.queue.events_log.append("flush")
        remaining = self.unflushed_count
        batch = list(self.pending)
        self.pending.clear()
        for idx, (topic, record) in enumerate(batch):
            if remaining > 0 and idx >= len(batch) - remaining:
                continue
            cb = record.get("callback")
            msg = _FakeMessage(topic=topic, key=record["key"], value=record["value"])
            if topic in self.fail_topics:
                if cb:
                    cb("BROKER_DELIVERY_FAILURE", msg)
            else:
                self.delivered.append(record)
                if cb:
                    cb(None, msg)
        return remaining


def _write_raw_article(base_dir: Path, rel_path: str, *, article_id: str, url: str, title: str, body: str) -> Path:
    target = base_dir / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "---\n"
        f"article_id: {article_id}\n"
        "media: elpais\n"
        "topic: economia\n"
        f"title: {title}\n"
        f"url: {url}\n"
        "published_at: 2026-12-16T09:00:00Z\n"
        "---\n\n"
        f"{body}\n",
        encoding="utf-8",
    )
    return target


class KafkaReliabilityTests(unittest.TestCase):
    def test_producer_validates_schema_and_uses_url_hash_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "raw"
            md = _write_raw_article(
                raw_dir,
                "elpais/2026-12-16/art1.md",
                article_id="art-1",
                url="https://elpais.com/economia/art1.html",
                title="Inflación estable en diciembre",
                body=" ".join(["contenido"] * 35),
            )
            fake_producer = _FakeProducer()

            with (
                patch("pipeline.streaming.producers.raw_article_producer.ensure_topics"),
                patch(
                    "pipeline.streaming.producers.raw_article_producer.build_producer",
                    return_value=fake_producer,
                ),
            ):
                summary = publish_raw_articles([md], input_dir=raw_dir, bootstrap_servers="fake:9092", strict=True)

            self.assertEqual(summary["queued"], 1)
            self.assertEqual(summary["published"], 1)
            self.assertEqual(summary["errors_count"], 0)
            self.assertEqual(len(fake_producer.delivered), 1)
            rec = fake_producer.delivered[0]
            event = RawArticleEvent.model_validate_json(rec["value"].decode("utf-8"))
            self.assertEqual(event.schema_version, SCHEMA_VERSION)
            self.assertEqual(rec["key"].decode("utf-8"), event.url_hash)

    def test_happy_path_commits_only_after_flush_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "raw"
            cleaned_dir = root / "cleaned"
            md = _write_raw_article(
                raw_dir,
                "elpais/2026-12-16/art1.md",
                article_id="art-1",
                url="https://elpais.com/economia/art1.html",
                title="Economía cierra el año al alza",
                body=" ".join(["noticia"] * 40),
            )
            raw_event = build_raw_article_event(md, raw_dir)
            queue = _FakeBrokerQueue(
                [_FakeMessage(offset=0, key=raw_event["url_hash"].encode(), value=json.dumps(raw_event).encode())]
            )
            fake_producer = _FakeProducer(queue)
            fake_consumer = _FakeConsumer(queue)

            with (
                patch("pipeline.streaming.consumers.article_cleaner_consumer.ensure_topics"),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.build_consumer", return_value=fake_consumer),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.build_producer", return_value=fake_producer),
            ):
                summary = consume_and_clean(
                    input_dir=raw_dir,
                    output_dir=cleaned_dir,
                    bootstrap_servers="fake:9092",
                    max_messages=1,
                )

            self.assertEqual(summary["consumed"], 1)
            self.assertEqual(summary["cleaned_ok"], 1)
            self.assertEqual(summary["errors"], 0)
            self.assertEqual(summary["dlq_sent"], 0)
            self.assertEqual(queue.committed_offsets, [0])

            # Confirm flush happened strictly BEFORE consumer.commit
            flush_idx = queue.events_log.index("flush")
            commit_idx = queue.events_log.index("commit:0")
            self.assertLess(flush_idx, commit_idx)

            cleaned_payload = CleanedArticleEvent.model_validate_json(
                fake_producer.delivered[0]["value"].decode("utf-8")
            )
            self.assertEqual(cleaned_payload.schema_version, SCHEMA_VERSION)
            self.assertEqual(cleaned_payload.url_hash, raw_event["url_hash"])

    def test_delivery_failure_skips_commit_and_redelivers_without_loss(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "raw"
            cleaned_dir = root / "cleaned"
            md = _write_raw_article(
                raw_dir,
                "elpais/2026-12-16/art2.md",
                article_id="art-2",
                url="https://elpais.com/economia/art2.html",
                title="Nuevo paquete de medidas fiscales",
                body=" ".join(["medidas"] * 40),
            )
            raw_event = build_raw_article_event(md, raw_dir)
            queue = _FakeBrokerQueue(
                [_FakeMessage(offset=0, key=raw_event["url_hash"].encode(), value=json.dumps(raw_event).encode())]
            )

            # First run: cleaned.articles delivery fails -> offset must NOT be committed
            failing_producer = _FakeProducer(queue, fail_topics={"cleaned.articles"})
            consumer_1 = _FakeConsumer(queue)

            with (
                patch("pipeline.streaming.consumers.article_cleaner_consumer.ensure_topics"),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.build_consumer", return_value=consumer_1),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.build_producer", return_value=failing_producer),
            ):
                first_run = consume_and_clean(
                    input_dir=raw_dir,
                    output_dir=cleaned_dir,
                    bootstrap_servers="fake:9092",
                    max_messages=1,
                )

            self.assertEqual(first_run["errors"], 1)
            self.assertEqual(first_run["cleaned_ok"], 0)
            self.assertEqual(queue.committed_offsets, [])

            # Second run after restart: message is redelivered, cleaned, delivered and committed
            queue.reset_to_uncommitted()
            healthy_producer = _FakeProducer(queue)
            consumer_2 = _FakeConsumer(queue)

            with (
                patch("pipeline.streaming.consumers.article_cleaner_consumer.ensure_topics"),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.build_consumer", return_value=consumer_2),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.build_producer", return_value=healthy_producer),
            ):
                second_run = consume_and_clean(
                    input_dir=raw_dir,
                    output_dir=cleaned_dir,
                    bootstrap_servers="fake:9092",
                    max_messages=1,
                )

            self.assertEqual(second_run["errors"], 0)
            self.assertEqual(second_run["cleaned_ok"], 1)
            self.assertEqual(queue.committed_offsets, [0])
            self.assertEqual(len(healthy_producer.delivered), 1)

    def test_corrupt_message_routes_to_dlq_with_headers_and_commits_after_dlq_ack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "raw"
            cleaned_dir = root / "cleaned"
            md = _write_raw_article(
                raw_dir,
                "elpais/2026-12-16/art3.md",
                article_id="art-3",
                url="https://elpais.com/economia/art3.html",
                title="Artículo válido tras mensaje corrupto",
                body=" ".join(["texto"] * 40),
            )
            valid_event = build_raw_article_event(md, raw_dir)
            queue = _FakeBrokerQueue(
                [
                    _FakeMessage(offset=0, key=b"bad", value=b"{not-valid-json"),
                    _FakeMessage(offset=1, key=valid_event["url_hash"].encode(), value=json.dumps(valid_event).encode()),
                ]
            )
            fake_producer = _FakeProducer(queue)
            fake_consumer = _FakeConsumer(queue)

            with (
                patch("pipeline.streaming.consumers.article_cleaner_consumer.ensure_topics"),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.build_consumer", return_value=fake_consumer),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.build_producer", return_value=fake_producer),
            ):
                summary = consume_and_clean(
                    input_dir=raw_dir,
                    output_dir=cleaned_dir,
                    bootstrap_servers="fake:9092",
                    max_messages=2,
                )

            self.assertEqual(summary["consumed"], 2)
            self.assertEqual(summary["dlq_sent"], 1)
            self.assertEqual(summary["cleaned_ok"], 1)
            self.assertEqual(summary["errors"], 0)
            self.assertEqual(queue.committed_offsets, [0, 1])

            dlq_records = [r for r in fake_producer.delivered if r["topic"] == "dlq.articles"]
            self.assertEqual(len(dlq_records), 1)
            dlq_payload = DeadLetterEvent.model_validate_json(dlq_records[0]["value"].decode("utf-8"))
            self.assertEqual(dlq_payload.source_offset, 0)
            self.assertEqual(dlq_payload.raw_payload, "{not-valid-json")
            header_keys = {k for k, _ in dlq_records[0]["headers"]}
            self.assertTrue({"error", "topic", "partition", "offset", "timestamp"}.issubset(header_keys))

    def test_dlq_delivery_failure_does_not_commit_offset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            queue = _FakeBrokerQueue([_FakeMessage(offset=0, key=b"bad", value=b"{not-valid-json")])
            failing_producer = _FakeProducer(queue, fail_topics={"dlq.articles"})
            fake_consumer = _FakeConsumer(queue)

            with (
                patch("pipeline.streaming.consumers.article_cleaner_consumer.ensure_topics"),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.build_consumer", return_value=fake_consumer),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.build_producer", return_value=failing_producer),
            ):
                summary = consume_and_clean(
                    input_dir=root / "raw",
                    output_dir=root / "cleaned",
                    bootstrap_servers="fake:9092",
                    max_messages=1,
                )

            self.assertEqual(summary["dlq_sent"], 0)
            self.assertEqual(summary["errors"], 1)
            self.assertEqual(queue.committed_offsets, [])

    def test_transient_clean_error_retries_and_permanent_failure_goes_to_dlq(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "raw"
            cleaned_dir = root / "cleaned"
            md1 = _write_raw_article(
                raw_dir,
                "elpais/2026-12-16/art_retry.md",
                article_id="art-retry",
                url="https://elpais.com/economia/retry.html",
                title="Artículo con fallo transitorio",
                body=" ".join(["contenido"] * 40),
            )
            md2 = _write_raw_article(
                raw_dir,
                "elpais/2026-12-16/art_perm.md",
                article_id="art-perm",
                url="https://elpais.com/economia/perm.html",
                title="Artículo con fallo permanente",
                body=" ".join(["contenido"] * 40),
            )
            ev1 = build_raw_article_event(md1, raw_dir)
            ev2 = build_raw_article_event(md2, raw_dir)
            queue = _FakeBrokerQueue(
                [
                    _FakeMessage(offset=0, key=ev1["url_hash"].encode(), value=json.dumps(ev1).encode()),
                    _FakeMessage(offset=1, key=ev2["url_hash"].encode(), value=json.dumps(ev2).encode()),
                ]
            )
            fake_producer = _FakeProducer(queue)
            fake_consumer = _FakeConsumer(queue)

            calls = {"art_retry": 0, "art_perm": 0}
            from pipeline.processing.clean_markdown import clean_article_file as real_clean

            def flaky_clean(src: Path, dst: Path, **kwargs: Any) -> dict[str, Any]:
                if src.name == "art_retry.md":
                    calls["art_retry"] += 1
                    if calls["art_retry"] == 1:
                        raise OSError("temporary IO glitch")
                    return real_clean(src, dst, **kwargs)
                calls["art_perm"] += 1
                raise ValueError("permanent parser crash")

            with (
                patch("pipeline.streaming.consumers.article_cleaner_consumer.ensure_topics"),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.build_consumer", return_value=fake_consumer),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.build_producer", return_value=fake_producer),
                patch("pipeline.streaming.consumers.article_cleaner_consumer.clean_article_file", side_effect=flaky_clean),
            ):
                summary = consume_and_clean(
                    input_dir=raw_dir,
                    output_dir=cleaned_dir,
                    bootstrap_servers="fake:9092",
                    max_messages=2,
                    max_retries=1,
                    retry_backoff_seconds=0.0,
                )

            self.assertEqual(calls["art_retry"], 2)
            self.assertEqual(calls["art_perm"], 2)
            self.assertEqual(summary["cleaned_ok"], 1)
            self.assertEqual(summary["dlq_sent"], 1)
            self.assertEqual(summary["errors"], 0)
            self.assertEqual(queue.committed_offsets, [0, 1])


if __name__ == "__main__":
    unittest.main()