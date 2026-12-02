"""Generate or resume the separate AI-only judgment matrix."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from evaluation.benchmark.runner import load_benchmark_data
from evaluation.dataset.annotations import complete_judgment_matrix
from evaluation.judge.client import (
    GENERATION_SETTINGS,
    MODEL_REPOSITORY,
    MODEL_REVISION,
    PROMPT_SHA256,
    PROMPT_VERSION,
    RESPONSE_SCHEMA_VERSION,
    LocalJudgeClient,
    review_provenance,
    validate_judgment_response,
)
from evaluation.judge.config import CACHE_ROOT, MODEL_FILENAME, MODEL_SHA256

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = PROJECT_ROOT / "evaluation/dataset"
DEFAULT_OUTPUT = DATASET_DIR / "judgments-ai.json"
DEFAULT_CACHE = CACHE_ROOT / "judgments-cache.jsonl"


def _canonical_json(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _cache_key(
    *,
    snapshot_id: str,
    query: Mapping[str, Any],
    article: Mapping[str, Any],
    approaches: list[dict[str, str]],
) -> str:
    inputs = {
        "snapshot_id": snapshot_id,
        "model_revision": MODEL_REVISION,
        "prompt_version": PROMPT_VERSION,
        "prompt_sha256": PROMPT_SHA256,
        # Validated cache entries are independent of the correction-only limit.
        "response_schema_version": RESPONSE_SCHEMA_VERSION,
        "generation_settings": {
            key: value
            for key, value in GENERATION_SETTINGS.items()
            if key != "retry_max_output_tokens"
        },
        "query_id": query["query_id"],
        "query_text": query["text"],
        "relevance_rubric": query["relevance_rubric"],
        "article_id": article["id"],
        "article_sha256": article["sha256"],
        "approaches": sorted(approaches, key=lambda item: item["approach_id"]),
    }
    return hashlib.sha256(_canonical_json(inputs)).hexdigest()


def _load_cache(path: Path) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return entries
    with path.open(encoding="utf-8") as cache_file:
        for line_number, line in enumerate(cache_file, start=1):
            try:
                entry = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid judge cache JSON on line {line_number}"
                ) from error
            if (
                not isinstance(entry, dict)
                or not isinstance(entry.get("cache_key"), str)
                or not isinstance(entry.get("judgment"), dict)
            ):
                raise ValueError(f"Invalid judge cache record on line {line_number}")
            cache_key = entry["cache_key"]
            if cache_key in entries:
                raise ValueError(f"Duplicate judge cache key on line {line_number}")
            entries[cache_key] = entry
    return entries


def _write_matrix(
    path: Path,
    *,
    snapshot_id: str,
    provenance: dict[str, str],
    query_coverage: dict[str, int],
    judgments: list[dict[str, object]],
) -> dict[str, object]:
    reviewed_count = sum(
        judgment["review_status"] == "ai_reviewed" for judgment in judgments
    )
    pair_count = len(judgments)
    result: dict[str, object] = {
        "schema_version": 1,
        "dataset": "AI-only",
        "status": "complete" if reviewed_count == pair_count else "partial",
        "snapshot_id": snapshot_id,
        "model": {
            "repository": MODEL_REPOSITORY,
            "revision": MODEL_REVISION,
            "filename": MODEL_FILENAME,
            "sha256": MODEL_SHA256,
        },
        "provenance": provenance,
        "query_coverage": query_coverage,
        "pair_count": pair_count,
        "reviewed_pair_count": reviewed_count,
        "coverage": reviewed_count / pair_count if pair_count else 0.0,
        "judgments": judgments,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as output_file:
            temporary_path = Path(output_file.name)
            json.dump(result, output_file, ensure_ascii=False, indent=2)
            output_file.write("\n")
            output_file.flush()
            os.fsync(output_file.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return result


def _judgment_record(
    response: Mapping[str, object],
    *,
    query_id: str,
    article_id: str,
    provenance: dict[str, str],
    query: Mapping[str, Any],
    article: Mapping[str, Any],
) -> dict[str, object]:
    pair_provenance = {
        **provenance,
        "article_sha256": str(article["sha256"]),
        "query_sha256": hashlib.sha256(
            _canonical_json(
                {
                    "text": query["text"],
                    "relevance_rubric": query["relevance_rubric"],
                }
            )
        ).hexdigest(),
    }
    return {
        "query_id": query_id,
        "article_id": article_id,
        **response,
        "review_status": "ai_reviewed",
        "review_provenance": pair_provenance,
    }


def run_judgment_matrix(
    data: dict[str, Any],
    *,
    approaches: list[dict[str, str]],
    infer: Callable[..., dict[str, object]],
    cache_path: Path,
    output_path: Path,
    pair_limit: int | None = None,
) -> dict[str, object]:
    if pair_limit is not None and pair_limit < 1:
        raise ValueError("pair_limit must be positive")

    query_by_id = {query["query_id"]: query for query in data["queries"]}
    article_by_id = data["articles"]
    approach_ids = {approach["approach_id"] for approach in approaches}
    provenance = review_provenance(data["snapshot_id"])
    cache = _load_cache(cache_path)
    matrix = complete_judgment_matrix(
        list(query_by_id),
        sorted(data["eligible_article_ids"]),
        [],
    )
    matrix_by_pair = {
        (str(judgment["query_id"]), str(judgment["article_id"])): judgment
        for judgment in matrix
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    processed_pairs = 0

    try:
        with cache_path.open("a", encoding="utf-8") as cache_file:
            for matrix_judgment in matrix:
                if pair_limit is not None and processed_pairs >= pair_limit:
                    break
                query_id = str(matrix_judgment["query_id"])
                article_id = str(matrix_judgment["article_id"])
                query = query_by_id[query_id]
                article = article_by_id[article_id]
                key = _cache_key(
                    snapshot_id=data["snapshot_id"],
                    query=query,
                    article=article,
                    approaches=approaches,
                )
                cached_entry = cache.get(key)
                if cached_entry is not None:
                    response = validate_judgment_response(
                        cached_entry["judgment"],
                        article_text=str(article["text"]),
                        approach_ids=set(approach_ids),
                    )
                    judgment_record = _judgment_record(
                        response,
                        query_id=query_id,
                        article_id=article_id,
                        provenance=provenance,
                        query=query,
                        article=article,
                    )
                else:
                    response = infer(
                        query=query,
                        article_text=str(article["text"]),
                        approaches=approaches,
                    )
                    response = validate_judgment_response(
                        response,
                        article_text=str(article["text"]),
                        approach_ids=approach_ids,
                    )
                    judgment_record = _judgment_record(
                        response,
                        query_id=query_id,
                        article_id=article_id,
                        provenance=provenance,
                        query=query,
                        article=article,
                    )
                    cache_entry = {
                        "cache_key": key,
                        "query_id": query_id,
                        "article_id": article_id,
                        "judgment": response,
                    }
                    cache_file.write(
                        json.dumps(cache_entry, ensure_ascii=False) + "\n"
                    )
                    cache_file.flush()
                    os.fsync(cache_file.fileno())
                    cache[key] = cache_entry

                matrix_by_pair[(query_id, article_id)].update(judgment_record)
                processed_pairs += 1
                if processed_pairs % 25 == 0:
                    _write_matrix(
                        output_path,
                        snapshot_id=data["snapshot_id"],
                        provenance=provenance,
                        query_coverage=data["query_coverage"],
                        judgments=matrix,
                    )
                    print(f"Judged or resumed {processed_pairs} pairs")
    finally:
        result = _write_matrix(
            output_path,
            snapshot_id=data["snapshot_id"],
            provenance=provenance,
            query_coverage=data["query_coverage"],
            judgments=matrix,
        )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="Process only the first N pairs")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")

    data = load_benchmark_data()
    approaches = json.loads(
        (DATASET_DIR / "approaches.json").read_text(encoding="utf-8")
    )
    with LocalJudgeClient() as judge:
        result = run_judgment_matrix(
            data,
            approaches=approaches,
            infer=judge.judge,
            cache_path=args.cache,
            output_path=args.output,
            pair_limit=args.limit,
        )
    print(
        f"AI-only matrix {result['status']}: "
        f"{result['reviewed_pair_count']}/{result['pair_count']} pairs "
        f"({result['coverage']:.1%}) at {args.output}"
    )


if __name__ == "__main__":
    main()
