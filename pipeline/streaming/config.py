"""Shared Kafka configuration and client helpers for egIA streaming."""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING, Any, Iterable, Sequence

if TYPE_CHECKING:
    from confluent_kafka import Consumer, Producer

DEFAULT_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
TOPIC_RAW_ARTICLES = os.getenv("KAFKA_RAW_TOPIC", "raw.articles")
TOPIC_CLEANED_ARTICLES = os.getenv("KAFKA_CLEANED_TOPIC", "cleaned.articles")
TOPIC_DLQ_ARTICLES = os.getenv("KAFKA_DLQ_TOPIC", "dlq.articles")
CONSUMER_GROUP_CLEANER = os.getenv("KAFKA_CLEANER_GROUP", "egia-markdown-cleaner")

logger = logging.getLogger("egia.kafka")


def get_bootstrap_servers(override: str | None = None) -> str:
    """Return the configured Kafka bootstrap servers string."""
    return override or os.getenv("KAFKA_BOOTSTRAP_SERVERS", DEFAULT_BOOTSTRAP_SERVERS)


def ensure_topics(
    topics: Iterable[str],
    *,
    bootstrap_servers: str | None = None,
    num_partitions: int = 1,
    replication_factor: int = 1,
) -> None:
    """Create Kafka topics idempotently if they do not already exist."""
    from confluent_kafka.admin import AdminClient, NewTopic

    servers = get_bootstrap_servers(bootstrap_servers)
    admin = AdminClient({"bootstrap.servers": servers})
    metadata = admin.list_topics(timeout=10)
    existing = set(metadata.topics.keys())
    missing = [
        NewTopic(t, num_partitions=num_partitions, replication_factor=replication_factor)
        for t in topics
        if t not in existing
    ]
    if not missing:
        return
    futures = admin.create_topics(missing)
    for topic_name, fut in futures.items():
        try:
            fut.result(timeout=10)
            logger.info("Created Kafka topic: %s", topic_name)
        except Exception as exc:
            # TopicAlreadyExists can happen under concurrent startup
            if "TOPIC_ALREADY_EXISTS" not in str(exc):
                raise


def build_producer(bootstrap_servers: str | None = None) -> Producer:
    """Build a reliable, idempotent ``confluent_kafka.Producer``."""
    from confluent_kafka import Producer

    return Producer(
        {
            "bootstrap.servers": get_bootstrap_servers(bootstrap_servers),
            "acks": "all",
            "enable.idempotence": True,
            "retries": 5,
            "retry.backoff.ms": 200,
            "delivery.timeout.ms": 30000,
            "linger.ms": 20,
        }
    )


def produce_batch_confirmed(
    producer: Producer,
    records: Sequence[dict[str, Any]],
    *,
    flush_timeout: float = 15.0,
) -> list[dict[str, str]]:
    """Produce a batch of Kafka records and confirm delivery via callback + ``flush()``.

    Each record dict must include ``topic``, ``key`` (bytes), ``value`` (bytes), and
    optionally ``headers``. Returns an empty list only when every record is confirmed.
    """
    if not records:
        return []

    errors: list[dict[str, str]] = []
    delivered = 0

    def _on_delivery(err: Any, msg: Any) -> None:
        nonlocal delivered
        if err is not None:
            raw_key = msg.key() if hasattr(msg, "key") and callable(msg.key) else None
            key_text = (
                raw_key.decode("utf-8", errors="replace")
                if isinstance(raw_key, (bytes, bytearray))
                else str(raw_key or "")
            )
            errors.append({"key": key_text, "error": str(err)})
        else:
            delivered += 1

    for rec in records:
        kwargs: dict[str, Any] = {
            "key": rec["key"],
            "value": rec["value"],
            "on_delivery": _on_delivery,
        }
        if rec.get("headers"):
            kwargs["headers"] = rec["headers"]
        while True:
            try:
                producer.produce(rec["topic"], **kwargs)
                break
            except BufferError:
                producer.poll(0.1)
        producer.poll(0)

    remaining = producer.flush(timeout=flush_timeout)
    if remaining:
        errors.append({"error": f"{remaining} Kafka message(s) remained unflushed"})
    if not errors and delivered < len(records):
        errors.append(
            {"error": f"Expected {len(records)} delivery confirmation(s), got {delivered}"}
        )
    return errors


def build_consumer(
    topics: list[str],
    *,
    group_id: str = CONSUMER_GROUP_CLEANER,
    bootstrap_servers: str | None = None,
    auto_offset_reset: str = "earliest",
) -> Consumer:
    """Build and subscribe a ``confluent_kafka.Consumer`` with manual offset commits."""
    from confluent_kafka import Consumer

    consumer = Consumer(
        {
            "bootstrap.servers": get_bootstrap_servers(bootstrap_servers),
            "group.id": group_id,
            "auto.offset.reset": auto_offset_reset,
            "enable.auto.commit": False,
        }
    )
    consumer.subscribe(topics)
    return consumer
