"""Prepare and check a metadata-only review for candidate training articles."""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

from evaluation.dataset.postgres_candidates import verify_inventory


def new_review(inventory: dict[str, Any]) -> dict[str, Any]:
    verify_inventory(inventory)
    return {
        "schema_version": 1,
        "inventory_records_sha256": inventory["records_sha256"],
        "articles": [
            {
                "article_id": article["article_id"],
                "content_sha256": article["content_sha256"],
                "partition": "unassigned",
                "exclusion_reason": None,
                "event_id": None,
                "event_evidence": None,
                "event_reviewer": None,
                "rights_status": "pending",
                "rights_scope": [],
                "rights_reference": None,
            }
            for article in inventory["articles"]
        ],
    }


def nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def check_review(inventory: dict[str, Any], review: dict[str, Any]) -> dict[str, Any]:
    verify_inventory(inventory)
    if review.get("schema_version") != 1:
        raise ValueError("Unsupported review schema")
    if review.get("inventory_records_sha256") != inventory["records_sha256"]:
        raise ValueError("Review does not match the candidate inventory")
    rows = review.get("articles")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Review articles must be a list of objects")
    source = {item["article_id"]: item for item in inventory["articles"]}
    reviewed_ids = [row.get("article_id") for row in rows]
    if len(reviewed_ids) != len(set(reviewed_ids)) or set(reviewed_ids) != set(source):
        raise ValueError("Review must contain each inventory article exactly once")

    counts: Counter[str] = Counter()
    partitions: Counter[str] = Counter()
    event_partitions: dict[str, set[str]] = {}
    body_partitions: dict[str, set[str]] = {}
    for row in rows:
        article = source[row["article_id"]]
        if row.get("content_sha256") != article["content_sha256"]:
            raise ValueError(f"Content fingerprint mismatch: {row['article_id']}")
        partition = row.get("partition")
        if partition not in {"unassigned", "train", "validation", "test", "excluded"}:
            raise ValueError(f"Unknown partition for {row['article_id']}")
        rights_status = row.get("rights_status")
        if rights_status not in {"pending", "approved", "denied"}:
            raise ValueError(f"Unknown rights status for {row['article_id']}")
        scope = row.get("rights_scope")
        if not isinstance(scope, list) or any(
            item not in {"training", "evaluation"} for item in scope
        ) or len(scope) != len(set(scope)):
            raise ValueError(f"Invalid rights scope for {row['article_id']}")
        partitions[partition] += 1
        if partition == "excluded":
            if not nonempty(row.get("exclusion_reason")):
                counts["exclusion_reason_missing"] += 1
            continue

        required_scope = {
            "train": "training",
            "validation": "evaluation",
            "test": "evaluation",
        }.get(partition)
        if (
            rights_status != "approved"
            or not scope
            or (required_scope is not None and required_scope not in scope)
            or not nonempty(row.get("rights_reference"))
        ):
            counts["rights_unresolved"] += 1
        event_id = row.get("event_id")
        if not all(nonempty(value) for value in (event_id, row.get("event_evidence"), row.get("event_reviewer"))):
            counts["event_review_incomplete"] += 1
        if nonempty(event_id) and event_id != event_id.strip():
            raise ValueError(f"Event ID must not have surrounding whitespace: {row['article_id']}")
        if partition == "unassigned":
            counts["unassigned"] += 1
            continue
        if nonempty(event_id):
            event_partitions.setdefault(event_id, set()).add(partition)
        body_partitions.setdefault(article["body_sha256"], set()).add(partition)

    counts["events_crossing_partitions"] = sum(len(parts) > 1 for parts in event_partitions.values())
    counts["exact_bodies_crossing_partitions"] = sum(len(parts) > 1 for parts in body_partitions.values())
    counts["missing_partitions"] = sum(not partitions[part] for part in ("train", "validation"))
    return {
        "articles": len(rows),
        "partitions": dict(sorted(partitions.items())),
        "metadata_blockers": {key: value for key, value in sorted(counts.items()) if value},
        "metadata_checks_passed": not any(counts.values()),
        "training_ready": False,
        "remaining_unverified": [
            "Rights references and event evidence must be verified by the responsible person.",
            "Near duplicates and related events may still cross partitions.",
            "No independent test, approved training pairs, model parity or GPU readiness is verified here.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--create", type=Path, help="Create a new pending review")
    group.add_argument("--check", type=Path, help="Check an existing review")
    args = parser.parse_args()
    with args.inventory.open(encoding="utf-8") as file:
        inventory = json.load(file)
    if args.create:
        review = new_review(inventory)
        fd = os.open(args.create, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(review, file, ensure_ascii=False, indent=2)
            file.write("\n")
    else:
        with args.check.open(encoding="utf-8") as file:
            review = json.load(file)
    result = check_review(inventory, review)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.check and not result["metadata_checks_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
