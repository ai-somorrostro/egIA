"""Profile article metadata from PostgreSQL without exporting article text."""

from __future__ import annotations

import json
from typing import Any


def collect_profile(cursor: Any) -> dict[str, Any]:
    cursor.execute(
        """
        SELECT transaction_timestamp(), count(*),
            min(published_at_utc), max(published_at_utc),
            min(scraped_at_utc), max(scraped_at_utc),
            count(*) FILTER (WHERE published_at_utc IS NULL),
            count(*) FILTER (WHERE scraped_at_utc IS NULL),
            count(*) FILTER (WHERE modified_at_utc IS NULL),
            count(*) FILTER (WHERE published_at_utc > transaction_timestamp()),
            count(*) FILTER (WHERE scraped_at_utc > transaction_timestamp()),
            count(*) FILTER (WHERE published_at_utc > scraped_at_utc),
            count(*) FILTER (WHERE modified_at_utc > scraped_at_utc)
        FROM articles
        """
    )
    row = cursor.fetchone()
    if row is None:
        raise RuntimeError("Article metadata query returned no aggregate row")
    keys = (
        "observed_at",
        "articles",
        "published_min",
        "published_max",
        "scraped_min",
        "scraped_max",
        "missing_published",
        "missing_scraped",
        "missing_modified",
        "published_after_observation",
        "scraped_after_observation",
        "published_after_scraped",
        "modified_after_scraped",
    )
    summary = {
        key: value.isoformat() if hasattr(value, "isoformat") else value
        for key, value in zip(keys, row, strict=True)
    }

    cursor.execute(
        """
        SELECT m.slug, count(*)
        FROM articles a JOIN media_sources m ON m.media_id = a.media_id
        GROUP BY m.slug ORDER BY count(*) DESC, m.slug
        """
    )
    media = [{"media": name, "articles": count} for name, count in cursor.fetchall()]
    cursor.execute(
        "SELECT language, count(*) FROM articles GROUP BY language ORDER BY count(*) DESC, language"
    )
    languages = [
        {"language": language, "articles": count} for language, count in cursor.fetchall()
    ]
    cursor.execute(
        """
        SELECT (scraped_at_utc AT TIME ZONE 'UTC')::date AS day, count(*)
        FROM articles
        GROUP BY day ORDER BY day DESC NULLS LAST LIMIT 45
        """
    )
    captures = [
        {"utc_day": day.isoformat() if day is not None else None, "articles": count}
        for day, count in cursor.fetchall()
    ]
    return {
        "schema_version": 1,
        "summary": summary,
        "media": media,
        "languages": languages,
        "capture_days_utc_latest_45": captures,
        "limitations": [
            "Current rows only; historical versions and event independence are not established.",
            "Date anomalies are signals, not proof of incorrect data.",
            "Registered languages have not been independently verified.",
        ],
    }


def main() -> None:
    import psycopg

    from storage.postgres.db import PostgresConfig

    kwargs = PostgresConfig.from_env().connect_kwargs()
    kwargs.update(
        connect_timeout=10,
        autocommit=True,
        options="-c default_transaction_read_only=on -c statement_timeout=15000",
    )
    with psycopg.connect(**kwargs) as conn:
        with conn.transaction():
            with conn.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                cursor.execute("SHOW transaction_read_only")
                if cursor.fetchone() != ("on",):
                    raise RuntimeError("PostgreSQL transaction is not read-only")
                profile = collect_profile(cursor)
    print(json.dumps(profile, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
