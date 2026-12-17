"""Build unapproved event and pair candidates from an annotated inventory."""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

from evaluation.dataset.phase1_review import nonempty
from evaluation.dataset.postgres_candidates import verify_inventory


def build_candidates(inventory: dict[str, Any], annotations: dict[str, Any]) -> dict[str, Any]:
    verify_inventory(inventory)
    if (
        annotations.get("schema_version") != 1
        or annotations.get("inventory_records_sha256") != inventory["records_sha256"]
    ):
        raise ValueError("Annotations do not match the candidate inventory")
    articles = {row["article_id"]: row for row in inventory["articles"]}
    groups = annotations.get("event_groups")
    singletons = annotations.get("event_singletons", [])
    exclusions = annotations.get("excluded_articles", [])
    negatives = annotations.get("negative_pairs")
    if (
        not isinstance(groups, list)
        or not isinstance(singletons, list)
        or not isinstance(exclusions, list)
        or not isinstance(negatives, list)
    ):
        raise ValueError("Event groups, singletons, exclusions and negative pairs must be lists")

    assigned: dict[str, str] = {}
    assigned_partitions: dict[str, str] = {}
    excluded_ids: set[str] = set()
    event_ids: set[str] = set()
    positive_pairs = []
    for group in groups:
        if not isinstance(group, dict):
            raise ValueError("Event group must be an object")
        event_id, ids = group.get("event_id"), group.get("article_ids")
        partition = group.get("partition")
        if (
            not nonempty(event_id)
            or event_id in event_ids
            or not nonempty(group.get("evidence"))
            or not isinstance(ids, list)
            or len(ids) < 2
            or any(not nonempty(article_id) for article_id in ids)
            or len(ids) != len(set(ids))
            or (partition is not None and partition not in {"train", "validation", "test"})
        ):
            raise ValueError("Invalid event group")
        event_ids.add(event_id)
        for article_id in ids:
            if article_id not in articles or article_id in assigned:
                raise ValueError(f"Unknown or repeated grouped article: {article_id}")
            assigned[article_id] = event_id
            if partition is not None:
                assigned_partitions[article_id] = partition
        for query_id in ids:
            for positive_id in ids:
                if query_id != positive_id:
                    pair_candidate = {
                        "query_article_id": query_id,
                        "positive_article_id": positive_id,
                        "event_id": event_id,
                        "provenance": "same_event_candidate_not_relevance_verified",
                    }
                    if partition is not None:
                        pair_candidate["partition"] = partition
                    positive_pairs.append(pair_candidate)

    for singleton in singletons:
        if not isinstance(singleton, dict):
            raise ValueError("Singleton event assignment must be an object")
        article_id = singleton.get("article_id")
        event_id = singleton.get("event_id")
        partition = singleton.get("partition")
        if (
            not nonempty(article_id)
            or not nonempty(event_id)
            or not nonempty(singleton.get("evidence"))
            or event_id in event_ids
            or (partition is not None and partition not in {"train", "validation", "test"})
        ):
            raise ValueError("Invalid singleton event assignment")
        if article_id not in articles or article_id in assigned:
            raise ValueError(f"Unknown or repeated classified article: {article_id}")
        event_ids.add(event_id)
        assigned[article_id] = event_id
        if partition is not None:
            assigned_partitions[article_id] = partition

    for exclusion in exclusions:
        if not isinstance(exclusion, dict):
            raise ValueError("Excluded article must be an object")
        article_id = exclusion.get("article_id")
        if not nonempty(article_id) or not nonempty(exclusion.get("reason")):
            raise ValueError("Invalid excluded article")
        if article_id not in articles or article_id in assigned or article_id in excluded_ids:
            raise ValueError(f"Unknown or repeated classified article: {article_id}")
        excluded_ids.add(article_id)

    negative_pairs = []
    seen_negatives: set[frozenset[str]] = set()
    for pair in negatives:
        if not isinstance(pair, dict):
            raise ValueError("Negative pair must be an object")
        ids = pair.get("article_ids")
        if (
            not isinstance(ids, list)
            or len(ids) != 2
            or any(not nonempty(article_id) for article_id in ids)
            or ids[0] == ids[1]
            or not nonempty(pair.get("evidence"))
        ):
            raise ValueError("Invalid negative pair")
        first, second = ids
        if first not in articles or second not in articles:
            raise ValueError("Negative pair references an unknown article")
        partition = pair.get("partition")
        if partition is not None:
            if partition not in {"train", "validation", "test"}:
                raise ValueError("Invalid negative pair partition")
            if (
                assigned_partitions.get(first) != partition
                or assigned_partitions.get(second) != partition
            ):
                raise ValueError("Negative pair partition does not match both articles")
        if first in assigned and assigned.get(second) == assigned[first]:
            raise ValueError("A negative pair cannot be in the same event group")
        key = frozenset(ids)
        if key in seen_negatives:
            raise ValueError("Duplicate negative pair")
        seen_negatives.add(key)
        negative_pairs.append(pair)

    return {
        "schema_version": 1,
        "inventory_records_sha256": inventory["records_sha256"],
        "status": "candidates_not_training_ready",
        "annotation_review_status": annotations.get("review_status", "unreviewed"),
        "training_ready": False,
        "event_groups": groups,
        "event_singleton_assignments": singletons,
        "excluded_articles": exclusions,
        "unassigned_article_ids": sorted(set(articles) - set(assigned) - excluded_ids),
        "excluded_article_ids": sorted(excluded_ids),
        "same_article_weak_pairs": [
            {
                "query_article_id": article_id,
                "positive_article_id": article_id,
                "query_field": "title",
                "positive_field": "body",
                "required_preprocessing": "remove_title_and_verify_passage",
                "provenance": "same_article_heuristic_unverified",
            }
            for article_id in sorted(articles)
        ],
        "same_event_pair_candidates": positive_pairs,
        "negative_pair_candidates": negative_pairs,
        "same_event_pair_counts_by_partition": dict(sorted(Counter(
            pair.get("partition", "unassigned") for pair in positive_pairs
        ).items())),
        "negative_pair_counts_by_partition": dict(sorted(Counter(
            pair.get("partition", "unassigned") for pair in negative_pairs
        ).items())),
        "limitations": [
            "All annotations are AI-generated candidates, not human-reviewed judgments.",
            "Singleton assignments do not establish that no other article covers the event.",
            "Singletons and exclusions are not positive-pair labels.",
            "Same event does not imply bidirectional relevance; negatives may be related.",
            "This builder does not validate title removal, body quality, rights, temporal splits or independent evaluation.",
            "These references contain no materialized passages and are not training-ready.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with args.inventory.open(encoding="utf-8") as file:
        inventory = json.load(file)
    with args.annotations.open(encoding="utf-8") as file:
        annotations = json.load(file)
    result = build_candidates(inventory, annotations)
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(json.dumps({
        "articles": len(inventory["articles"]),
        "event_groups": len(result["event_groups"]),
        "unassigned": len(result["unassigned_article_ids"]),
        "same_article_weak_pairs": len(result["same_article_weak_pairs"]),
        "same_event_pair_candidates": len(result["same_event_pair_candidates"]),
        "negative_pair_candidates": len(result["negative_pair_candidates"]),
        "training_ready": False,
    }))


if __name__ == "__main__":
    main()
