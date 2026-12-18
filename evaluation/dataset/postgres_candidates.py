"""Export an unapproved PostgreSQL article inventory without copying article text."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def canonical_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Database timestamps must include a timezone")
    return value.astimezone(timezone.utc).isoformat()


def inventory_counts(articles: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "articles": len(articles),
        "media": dict(sorted(Counter(a["media"] for a in articles).items())),
        "languages": dict(sorted(Counter(a["language"] for a in articles).items())),
        "quality_flags": dict(sorted(Counter(
            flag for article in articles for flag in article["quality_flags"]
        ).items())),
    }


def build_inventory(cursor: Any) -> dict[str, Any]:
    cursor.execute("SELECT transaction_timestamp()")
    row = cursor.fetchone()
    if not row:
        raise RuntimeError("Could not read the transaction timestamp")
    observed = row[0]
    observed_text = iso_utc(observed)
    if observed_text is None:
        raise ValueError("Transaction timestamp is missing")

    cursor.execute(
        """
        SELECT a.article_id, m.slug, t.slug, a.language, a.source_origin,
            a.published_at_utc, a.modified_at_utc, a.scraped_at_utc,
            a.ingested_at, a.updated_at, a.word_count,
            encode(sha256(convert_to(a.body, 'UTF8')), 'hex'),
            encode(sha256(convert_to(
                jsonb_build_array(a.title, a.description, a.body, a.url)::text,
                'UTF8')), 'hex')
        FROM articles a
        JOIN media_sources m ON m.media_id = a.media_id
        JOIN topics t ON t.topic_id = a.topic_id
        ORDER BY a.article_id
        """
    )
    articles = []
    seen: set[str] = set()
    for row in cursor:
        (
            article_id, media, topic, language, origin, published, modified,
            scraped, ingested, updated, word_count, body_hash, content_hash,
        ) = row
        if not isinstance(article_id, str) or not article_id or article_id in seen:
            raise ValueError(f"Missing or duplicate article ID: {article_id!r}")
        seen.add(article_id)
        flags = []
        if published is None:
            flags.append("missing_published")
        if scraped is None:
            flags.append("missing_scraped")
        if modified is None:
            flags.append("missing_modified")
        if published is not None and published > observed:
            flags.append("published_after_observation")
        if scraped is not None and scraped > observed:
            flags.append("scraped_after_observation")
        if published is not None and scraped is not None and published > scraped:
            flags.append("published_after_scraped")
        if modified is not None and scraped is not None and modified > scraped:
            flags.append("modified_after_scraped")
        articles.append(
            {
                "article_id": article_id,
                "media": media,
                "topic": topic,
                "language": language,
                "source_origin": origin,
                "published_at_utc": iso_utc(published),
                "modified_at_utc": iso_utc(modified),
                "scraped_at_utc": iso_utc(scraped),
                "ingested_at_utc": iso_utc(ingested),
                "updated_at_utc": iso_utc(updated),
                "word_count": word_count,
                "body_sha256": body_hash,
                "content_sha256": content_hash,
                "quality_flags": flags,
            }
        )
    if not articles:
        raise ValueError("The articles query returned no records")
    return {
        "schema_version": 1,
        "status": "unreviewed_not_authorized_for_training",
        "observed_at_utc": observed_text,
        "source": "egia PostgreSQL current articles",
        "content_hash_definition": "sha256 UTF-8 bytes of PostgreSQL jsonb_build_array(title, description, body, url)::text",
        "records_sha256": hashlib.sha256(canonical_bytes(articles)).hexdigest(),
        "counts": inventory_counts(articles),
        "limitations": [
            "References and hashes only; article text and historical versions are not frozen.",
            "All rights, event groups, deduplication and data quality require review.",
            "No training, validation or test split or relevance labels have been assigned.",
        ],
        "articles": articles,
    }


def verify_inventory(inventory: dict[str, Any]) -> None:
    if inventory["status"] != "unreviewed_not_authorized_for_training":
        raise ValueError("Unexpected inventory status")
    articles = inventory["articles"]
    if inventory_counts(articles) != inventory["counts"]:
        raise ValueError("Inventory counts do not match")
    if len({a["article_id"] for a in articles}) != len(articles):
        raise ValueError("Duplicate article IDs")
    if hashlib.sha256(canonical_bytes(articles)).hexdigest() != inventory["records_sha256"]:
        raise ValueError("Article records do not match their checksum")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path, help="Verify a saved inventory without accessing PostgreSQL")
    args = parser.parse_args()
    if args.verify:
        with args.verify.open(encoding="utf-8") as file:
            inventory = json.load(file)
        verify_inventory(inventory)
        print(json.dumps(inventory["counts"], ensure_ascii=False, indent=2))
        return

    import psycopg

    from storage.postgres.db import PostgresConfig

    kwargs = PostgresConfig.from_env().connect_kwargs()
    kwargs.update(
        connect_timeout=10,
        autocommit=True,
        options="-c default_transaction_read_only=on -c statement_timeout=60000",
    )
    with psycopg.connect(**kwargs) as conn:
        with conn.transaction():
            with conn.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                cursor.execute("SHOW transaction_read_only")
                if cursor.fetchone() != ("on",):
                    raise RuntimeError("PostgreSQL transaction is not read-only")
                inventory = build_inventory(cursor)
    verify_inventory(inventory)
    json.dump(inventory, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
