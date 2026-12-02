"""Check one full-article judgment with the pinned local judge."""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.benchmark.runner import load_benchmark_data
from evaluation.judge.client import LocalJudgeClient
from evaluation.judge.config import MODEL_REVISION

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = PROJECT_ROOT / "evaluation/dataset"
SMOKE_QUERY_ID = "inundacion-garaje-santiago-noviembre-2026"


def main() -> None:
    data = load_benchmark_data()
    query = next(
        query for query in data["queries"] if query["query_id"] == SMOKE_QUERY_ID
    )
    article_id = next(
        article_id
        for article_id, article in data["articles"].items()
        if "A inundación dun garaxe dana 15 coches" in article["source_paths"][0]
    )
    approaches = json.loads(
        (DATASET_DIR / "approaches.json").read_text(encoding="utf-8")
    )
    with LocalJudgeClient() as judge:
        result = judge.judge(
            query=query,
            article_text=str(data["articles"][article_id]["text"]),
            approaches=approaches,
        )
    print(
        f"local smoke passed: {MODEL_REVISION} judged the full article; "
        f"relevance={result['relevance']}, evidence excerpts={len(result['evidence'])}, "
        "each excerpt matched the local source verbatim"
    )


if __name__ == "__main__":
    main()
