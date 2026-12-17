"""Prepare a provisional temporal split without training or copying articles."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

DATASET = Path(__file__).resolve().parent
TRAIN_END = date(2026, 10, 31)
VALIDATION_END = date(2026, 11, 19)
TEST_QUERIES = (
    "ataque-ruso-kiev-noviembre-2026",
    "incendio-vivienda-berriozar-noviembre-2026",
    "incendio-formentor-noviembre-2026",
    "inundacion-garaje-santiago-noviembre-2026",
)


def build_split(
    snapshot: dict[str, Any],
    queries: list[dict[str, Any]],
    events: list[dict[str, Any]],
    judgments: list[dict[str, Any]],
    event_groups: dict[str, Any] | None = None,
) -> dict[str, Any]:
    articles = {item["id"]: item for item in snapshot["articles"]}
    if len(articles) != len(snapshot["articles"]):
        raise ValueError("Duplicate article id in snapshot")
    event_partitions = {item["event_id"]: item["partition"] for item in events}
    if len(event_partitions) != len(events):
        raise ValueError("Duplicate event id")
    query_ids = {item["query_id"] for item in queries}
    if len(query_ids) != len(queries):
        raise ValueError("Duplicate query id")
    evaluation_queries = {
        item["query_id"]
        for item in queries
        if event_partitions[item["event_id"]] == "evaluation"
    }
    if not set(TEST_QUERIES).issubset(evaluation_queries):
        raise ValueError("Candidate test queries must exist in the evaluation partition")

    overlaps: dict[str, set[str]] = defaultdict(set)
    for row in judgments:
        if row["query_id"] not in query_ids or row["article_id"] not in articles:
            raise ValueError("Judgment references an unknown query or article")
        if (
            row["query_id"] in evaluation_queries
            and row.get("review_status") in {"human_reviewed", "ai_reviewed"}
            and row.get("relevance") == 1
        ):
            overlaps[row["article_id"]].add(row["query_id"])

    groups: dict[str, list[dict[str, Any]]] = {
        "train_candidates": [],
        "validation_candidates": [],
        "test_candidates": [],
        "quarantine": [],
    }
    for article_id, article in sorted(articles.items()):
        editorial = article["dates"].get("editorial") or {}
        normalized = editorial.get("normalized")
        precision = editorial.get("precision")
        record: dict[str, Any] = {
            "article_id": article_id,
            "editorial_date": normalized,
            "source_paths": article["source_paths"],
        }
        if not isinstance(normalized, str) or precision not in {"day", "minute", "second"}:
            groups["quarantine"].append({**record, "reason": "unknown_editorial_date"})
            continue
        try:
            if precision == "day":
                day = date.fromisoformat(normalized)
            else:
                day = datetime.fromisoformat(normalized).date()
        except ValueError as exc:
            raise ValueError(f"Invalid editorial date for {article_id}") from exc
        if day <= VALIDATION_END and article_id in overlaps:
            groups["quarantine"].append(
                {
                    **record,
                    "reason": "potential_evaluation_event_overlap",
                    "linked_evaluation_queries": sorted(overlaps[article_id]),
                }
            )
        elif day <= TRAIN_END:
            groups["train_candidates"].append(record)
        elif day <= VALIDATION_END:
            groups["validation_candidates"].append(record)
        else:
            groups["test_candidates"].append(record)

    if event_groups is not None:
        if event_groups["snapshot_id"] != snapshot["snapshot_id"]:
            raise ValueError("Event groups and snapshot differ")
        grouped_ids: set[str] = set()
        group_names: set[str] = set()
        for event in event_groups["groups"]:
            ids = event["article_ids"]
            if len(ids) < 2 or len(set(ids)) != len(ids) or not set(ids) <= articles.keys():
                raise ValueError(f"Invalid event group: {event['event_id']}")
            if event["event_id"] in group_names or grouped_ids.intersection(ids):
                raise ValueError("Duplicate or overlapping event groups require review")
            group_names.add(event["event_id"])
            grouped_ids.update(ids)
            quarantine_ids = {row["article_id"] for row in groups["quarantine"]}
            test_ids = {row["article_id"] for row in groups["test_candidates"]}
            val_ids = {row["article_id"] for row in groups["validation_candidates"]}
            for name in ("train_candidates", "validation_candidates"):
                keep = []
                for row in groups[name]:
                    article_id = row["article_id"]
                    other_ids = set(ids) - {article_id}
                    risk = bool(other_ids & (quarantine_ids | test_ids))
                    if name == "train_candidates":
                        risk = risk or bool(other_ids & val_ids)
                    if article_id in ids and risk:
                        groups["quarantine"].append(
                            {
                                **row,
                                "reason": "known_related_event",
                                "event_id": event["event_id"],
                                "related_article_ids": sorted(other_ids),
                            }
                        )
                    else:
                        keep.append(row)
                groups[name] = keep

    return {
        "schema_version": 1,
        "status": "blocked_provisional_not_training_ready",
        "snapshot_id": snapshot["snapshot_id"],
        "cutoffs": {
            "train_end_inclusive": TRAIN_END.isoformat(),
            "validation_end_inclusive": VALIDATION_END.isoformat(),
            "date_basis": "editorial day, not verified historical availability",
        },
        "selection": {
            "quarantine": "Pre-test articles with any human- or AI-reviewed positive for any existing evaluation query, plus articles without a usable date.",
            "caution": "AI positives can be wrong and absence of an association does not establish event independence.",
        },
        "candidate_test_queries": list(TEST_QUERIES),
        "test_caution": "These queries and judgments were already used in a benchmark and are not an untouched holdout.",
        "groups": groups,
        "counts": {name: len(items) for name, items in groups.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--known-event-groups",
        action="store_true",
        help="Also quarantine pre-test articles linked to known event overlaps",
    )
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite {args.output}")

    names = ("corpus-snapshot.json", "queries.json", "events.json", "judgments-ai.json", "judgments.json")
    raw = {name: (DATASET / name).read_bytes() for name in names}
    parsed = {name: json.loads(content) for name, content in raw.items()}
    snapshot = parsed["corpus-snapshot.json"]
    ai_matrix = parsed["judgments-ai.json"]
    if ai_matrix.get("snapshot_id") != snapshot["snapshot_id"]:
        raise ValueError("AI matrix and snapshot differ")
    if args.known_event_groups:
        name = "phase1-known-event-groups.json"
        raw[name] = (DATASET / name).read_bytes()
        parsed[name] = json.loads(raw[name])
    split = build_split(
        snapshot,
        parsed["queries.json"],
        parsed["events.json"],
        ai_matrix["judgments"] + parsed["judgments.json"],
        parsed.get("phase1-known-event-groups.json"),
    )
    if args.known_event_groups:
        split["selection"]["known_event_groups"] = (
            "Pre-test candidates linked to quarantined, test or later-partition articles are also quarantined; groups are incomplete."
        )
    split["input_sha256"] = {
        name: hashlib.sha256(content).hexdigest() for name, content in raw.items()
    }
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(split, file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(json.dumps(split["counts"], ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
