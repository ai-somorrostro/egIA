"""Select a reproducible 100-article candidate sample from a PostgreSQL inventory."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from evaluation.dataset.postgres_candidates import canonical_bytes, inventory_counts, verify_inventory

SAMPLE_SIZE = 100
SEED = "42"
BLOCKING_FLAGS = frozenset(
    {
        "missing_published",
        "missing_scraped",
        "published_after_observation",
        "scraped_after_observation",
        "published_after_scraped",
        "modified_after_scraped",
    }
)


def build_sample(inventory: dict[str, Any]) -> dict[str, Any]:
    verify_inventory(inventory)
    articles = inventory["articles"]
    body_counts = Counter(article["body_sha256"] for article in articles)
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    excluded = Counter()
    for article in articles:
        reasons = BLOCKING_FLAGS.intersection(article["quality_flags"])
        if reasons:
            excluded["blocking_date_flags"] += 1
        if body_counts[article["body_sha256"]] > 1:
            excluded["duplicate_body_hash"] += 1
        if not reasons and body_counts[article["body_sha256"]] == 1:
            groups[article["media"]].append(article)

    eligible_count = sum(len(group) for group in groups.values())
    if eligible_count < SAMPLE_SIZE:
        raise ValueError(f"Only {eligible_count} eligible articles; {SAMPLE_SIZE} required")
    if len(groups) > SAMPLE_SIZE:
        raise ValueError("More media groups than sample slots")

    quotas = {media: 1 for media in groups}
    remaining = SAMPLE_SIZE - len(groups)
    capacity = eligible_count - len(groups)
    if remaining:
        remainders = {}
        for media, group in groups.items():
            quota, remainder = divmod(remaining * (len(group) - 1), capacity)
            quotas[media] += quota
            remainders[media] = remainder
        left = SAMPLE_SIZE - sum(quotas.values())
        for media in sorted(groups, key=lambda key: (-remainders[key], key))[:left]:
            quotas[media] += 1

    selected = []
    for media, group in sorted(groups.items()):
        ordered = sorted(
            group,
            key=lambda article: (
                hashlib.sha256(f"{SEED}\0{article['article_id']}".encode("utf-8")).digest(),
                article["article_id"],
            ),
        )
        selected.extend(ordered[: quotas[media]])
    selected.sort(key=lambda article: article["article_id"])
    if len(selected) != SAMPLE_SIZE:
        raise RuntimeError("Sampling did not produce the requested number of articles")

    return {
        **inventory,
        "records_sha256": hashlib.sha256(canonical_bytes(selected)).hexdigest(),
        "counts": inventory_counts(selected),
        "selection": {
            "parent_records_sha256": inventory["records_sha256"],
            "seed": SEED,
            "method": "one per media then proportional largest remainder; within media order by SHA256(seed + NUL + article_id)",
            "eligible_count": eligible_count,
            "excluded_counts_may_overlap": dict(sorted(excluded.items())),
            "blocking_flags": sorted(BLOCKING_FLAGS),
            "missing_modified_is_not_blocking": True,
            "limitations": "Exact body hashes only; no event grouping, near-duplicate detection, rights verification or independent evaluation.",
        },
        "articles": selected,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with args.input.open(encoding="utf-8") as file:
        sample = build_sample(json.load(file))
    verify_inventory(sample)
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        json.dump(sample, output, ensure_ascii=False, indent=2)
        output.write("\n")
    print(json.dumps(sample["counts"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
