"""Shared Kafka configuration and client helpers for egIA streaming."""

from __future__ import annotations

import logging
import os
from typing import Iterable

from confluent_kafka import Consumer, Producer
from confluent_kafka.admin import AdminClient, NewTopic

DEFAULT_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
TOPIC_RAW_ARTICLES = os.getenv("KAFKA_RAW_TOPIC", "raw.articles")
TOPIC_CLEANED_ARTICLES = os.getenv("KAFKA_CLEANED_TOPIC", "cleaned.articles")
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
    """Build a configured ``confluent_kafka.Producer``."""
    return Producer(
        {
            "bootstrap.servers": get_bootstrap_servers(bootstrap_servers),
            "acks": "all",
            "retries": 3,
            "linger.ms": 20,
        }
    )


def build_consumer(
    topics: list[str],
    *,
    group_id: str = CONSUMER_GROUP_CLEANER,
    bootstrap_servers: str | None = None,
    auto_offset_reset: str = "earliest",
) -> Consumer:
    """Build and subscribe a ``confluent_kafka.Consumer`` with manual offset commits."""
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
