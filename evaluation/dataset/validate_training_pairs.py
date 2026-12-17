"""Validate reviewed training triplets against the candidate inventory."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from evaluation.dataset.phase1_review import check_review, nonempty


def validate_pairs(
    inventory: dict[str, Any], review: dict[str, Any], data: dict[str, Any]
) -> dict[str, int]:
    review_result = check_review(inventory, review)
    if not review_result["metadata_checks_passed"]:
        raise ValueError("Candidate metadata review still has blockers")
    if (
        data.get("schema_version") != 1
        or data.get("inventory_records_sha256") != inventory["records_sha256"]
    ):
        raise ValueError("Pairs do not match the candidate inventory")
    pairs = data.get("pairs")
    if not isinstance(pairs, list) or not pairs:
        raise ValueError("At least one training pair is required")
    articles = {row["article_id"]: row for row in review["articles"]}
    queries: dict[str, tuple[str, str, str, str | None]] = {}
    positives: dict[str, set[str]] = {}
    negatives: dict[str, set[str]] = {}
    seen = set()
    for pair in pairs:
        if not isinstance(pair, dict) or not all(
            nonempty(pair.get(key))
            for key in (
                "query_id", "query_text", "event_id", "positive_article_id",
                "negative_article_id", "positive_evidence", "negative_evidence", "reviewer",
            )
        ):
            raise ValueError("Each pair requires a query, article IDs, event and evidence")
        query_id = pair["query_id"]
        event_id = pair["event_id"]
        positive_id = pair["positive_article_id"]
        negative_id = pair["negative_article_id"]
        partition = pair.get("partition", "train")
        if partition not in {"train", "validation"}:
            raise ValueError(f"Unknown triplet partition: {query_id}")
        query_article_id = pair.get("query_article_id")
        if query_article_id is not None:
            if not nonempty(query_article_id) or query_article_id not in articles:
                raise ValueError(f"Unknown query article: {query_id}")
            query_article = articles[query_article_id]
            if (
                query_article["partition"] != partition
                or query_article["event_id"] != event_id
                or query_article_id == positive_id
            ):
                raise ValueError(f"Query article has inconsistent event or partition: {query_id}")
        key = (query_id, positive_id, negative_id)
        if key in seen:
            raise ValueError(f"Duplicate training triplet: {query_id}")
        seen.add(key)
        if positive_id not in articles or negative_id not in articles:
            raise ValueError(f"Unknown article in triplet: {query_id}")
        positive, negative = articles[positive_id], articles[negative_id]
        if positive["partition"] != partition or negative["partition"] != partition:
            raise ValueError(f"Triplet contains an article from another partition: {query_id}")
        if positive["event_id"] != event_id or negative["event_id"] == event_id:
            raise ValueError(f"Triplet has inconsistent or identical events: {query_id}")
        signature = (pair["query_text"], event_id, partition, query_article_id)
        if query_id in queries and queries[query_id] != signature:
            raise ValueError(f"Query ID has inconsistent text or event: {query_id}")
        queries[query_id] = signature
        positives.setdefault(query_id, set()).add(positive_id)
        negatives.setdefault(query_id, set()).add(negative_id)
    if any(positives[key] & negatives[key] for key in queries):
        raise ValueError("An article is both positive and negative for a query")
    return {"triplets": len(pairs), "queries": len(queries)}


def validate_passage_references(
    pairs_data: dict[str, Any], passages_data: dict[str, Any]
) -> dict[str, int]:
    if (
        passages_data.get("schema_version") != 1
        or passages_data.get("inventory_records_sha256")
        != pairs_data.get("inventory_records_sha256")
    ):
        raise ValueError("Passages do not match the candidate inventory")
    passages = passages_data.get("passages")
    if not isinstance(passages, list):
        raise ValueError("Passages must be a list")
    by_chunk_id = {row.get("chunk_id"): row for row in passages if isinstance(row, dict)}
    if (
        len(by_chunk_id) != len(passages)
        or any(not nonempty(chunk_id) for chunk_id in by_chunk_id)
    ):
        raise ValueError("Passage chunk IDs must be unique and non-empty")

    checked = 0
    for pair in pairs_data["pairs"]:
        for role, article_key in (
            ("positive", "positive_article_id"),
            ("negative", "negative_article_id"),
        ):
            chunk_id = pair.get(f"{role}_passage_chunk_id")
            passage = by_chunk_id.get(chunk_id)
            if passage is None or not nonempty(passage.get("text")):
                raise ValueError(f"Missing {role} passage reference: {pair['query_id']}")
            if (
                passage.get("article_id") != pair[article_key]
                or passage.get("partition") != pair.get("partition", "train")
                or not nonempty(passage.get("event_id"))
                or (
                    role == "positive"
                    and passage.get("event_id") != pair["event_id"]
                )
                or (
                    role == "negative"
                    and passage.get("event_id") == pair["event_id"]
                )
            ):
                raise ValueError(f"Inconsistent {role} passage metadata: {pair['query_id']}")
            expected_hash = hashlib.sha256(passage["text"].encode("utf-8")).hexdigest()
            if passage.get("text_sha256") != expected_hash:
                raise ValueError(f"Corrupt {role} passage text: {pair['query_id']}")
            checked += 1
    return {"passage_references": checked}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--pairs", type=Path, required=True)
    parser.add_argument("--passages", type=Path)
    args = parser.parse_args()

    def load(path: Path) -> dict[str, Any]:
        with path.open(encoding="utf-8") as file:
            return json.load(file)

    pairs = load(args.pairs)
    result = validate_pairs(load(args.inventory), load(args.review), pairs)
    if args.passages:
        result.update(validate_passage_references(pairs, load(args.passages)))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
