"""Compare saved candidate references against a fresh PostgreSQL inventory."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from evaluation.dataset.postgres_candidates import verify_inventory

FIELDS = (
    "media",
    "topic",
    "language",
    "source_origin",
    "published_at_utc",
    "modified_at_utc",
    "scraped_at_utc",
    "ingested_at_utc",
    "updated_at_utc",
    "word_count",
    "body_sha256",
    "content_sha256",
)


def compare(selected: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    verify_inventory(selected)
    verify_inventory(current)
    current_by_id = {article["article_id"]: article for article in current["articles"]}
    missing = []
    changed = []
    for article in selected["articles"]:
        article_id = article["article_id"]
        actual = current_by_id.get(article_id)
        if actual is None:
            missing.append(article_id)
            continue
        fields = [key for key in FIELDS if article[key] != actual[key]]
        if fields:
            changed.append({"article_id": article_id, "fields": fields})
    return {
        "selected_records_sha256": selected["records_sha256"],
        "current_observed_at_utc": current["observed_at_utc"],
        "checked": len(selected["articles"]),
        "missing": missing,
        "changed": changed,
        "limitations": [
            "Matching current hashes do not preserve historical versions or prove usage rights.",
            "Events, near duplicates, splits and relevance labels are not verified.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selected", type=Path, required=True)
    parser.add_argument("--current", type=Path, help="Current inventory JSON; defaults to stdin")
    args = parser.parse_args()
    with args.selected.open(encoding="utf-8") as file:
        selected = json.load(file)
    if args.current:
        with args.current.open(encoding="utf-8") as file:
            current = json.load(file)
    else:
        current = json.load(sys.stdin)
    result = compare(selected, current)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["missing"] or result["changed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
