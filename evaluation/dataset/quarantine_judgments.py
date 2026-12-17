"""Withdraw specifically audited AI judgments without modifying the original matrix."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

DATASET = Path(__file__).resolve().parent
DATA = DATASET.parents[1] / "data"


def quarantine(
    matrix_bytes: bytes,
    audit: dict[str, Any],
    data_dir: Path,
) -> dict[str, Any]:
    if hashlib.sha256(matrix_bytes).hexdigest() != audit["judgments_sha256"]:
        raise ValueError("AI matrix hash differs from audited version")
    matrix = json.loads(matrix_bytes)
    if matrix["snapshot_id"] != audit["snapshot_id"]:
        raise ValueError("AI matrix and audit refer to different snapshots")
    if audit["action"] != "withdraw_positive_pending_independent_review":
        raise ValueError("Unsupported audit action")

    pending: dict[tuple[str, str], str] = {}
    for article in audit["articles"]:
        article_id = article["article_id"]
        source = (data_dir / article["source_path"]).resolve()
        source.relative_to(data_dir.resolve())
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if article_id != f"sha256:{digest}":
            raise ValueError(f"Article differs from audited content: {article_id}")
        for query_id in article["query_ids"]:
            key = (query_id, article_id)
            if key in pending:
                raise ValueError(f"Duplicate audited pair: {key}")
            pending[key] = article["reason"]

    result = []
    seen: set[tuple[str, str]] = set()
    for row in matrix["judgments"]:
        key = (row["query_id"], row["article_id"])
        if key in seen:
            raise ValueError(f"Duplicate matrix pair: {key}")
        seen.add(key)
        if key not in pending:
            result.append(dict(row))
            continue
        if row.get("review_status") != "ai_reviewed" or row.get("relevance") != 1:
            raise ValueError(f"Audited pair is not an AI positive: {key}")
        result.append(
            {
                "query_id": key[0],
                "article_id": key[1],
                "relevance": None,
                "approaches": [],
                "review_status": "unreviewed",
                "quarantine_provenance": {
                    "reason": pending[key],
                    "reviewer": audit["reviewer"],
                    "original_judgment": row,
                },
            }
        )
    missing = pending.keys() - seen
    if missing:
        raise ValueError(f"Audited pairs absent from AI matrix: {sorted(missing)}")
    return {
        **matrix,
        "dataset": "AI-only-partial-with-quarantined-judgments",
        "judgments": result,
        "quarantine": {
            "withdrawn_count": len(pending),
            "audit": "phase1-judgment-quarantine.json",
            "limitations": audit["limitations"],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional new JSON output; never overwrites")
    args = parser.parse_args()
    matrix_bytes = (DATASET / "judgments-ai.json").read_bytes()
    audit = json.loads((DATASET / "phase1-judgment-quarantine.json").read_text(encoding="utf-8"))
    result = quarantine(matrix_bytes, audit, DATA)
    if args.output is not None:
        with args.output.open("x", encoding="utf-8") as file:
            json.dump(result, file, ensure_ascii=False, indent=2)
            file.write("\n")
    print(f"Withdrawn AI positives: {result['quarantine']['withdrawn_count']}")


if __name__ == "__main__":
    main()
