"""Evaluate local 1024-dimensional Nemotron similarity without indexing."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from evaluation.benchmark.metrics import ranking_metrics_by_review_status
from evaluation.benchmark.retrieval import score_articles
from evaluation.benchmark.runner import PROJECT_ROOT, load_benchmark_data
from pipeline.processing.clean_markdown import _split_frontmatter, clean_markdown_body
from rag.chunking import chunk_markdown_article
from rag.embeddings import EmbeddingConfig, VLLMEmbeddingClient


def prepare_chunks(articles: dict[str, dict[str, object]]) -> list[dict[str, str]]:
    chunks = []
    for article_id, article in sorted(articles.items()):
        source_paths = article["source_paths"]
        if not isinstance(source_paths, list) or not source_paths:
            raise ValueError(f"Missing source path for {article_id}")
        source = (PROJECT_ROOT / "data" / source_paths[0]).resolve()
        source.relative_to((PROJECT_ROOT / "data").resolve())
        raw = source.read_bytes()
        if hashlib.sha256(raw).hexdigest() != article["sha256"]:
            raise ValueError(f"Source content differs from snapshot: {source}")
        metadata, raw_body = _split_frontmatter(raw.decode("utf-8"))
        title = str(metadata.get("title") or "")
        body = clean_markdown_body(
            raw_body, media=str(metadata.get("media") or ""), title=title
        )
        article_chunks = chunk_markdown_article(article_id, body, title=title)
        if not article_chunks:
            raise ValueError(f"Production cleaner produced no chunks for {article_id}")
        chunks.extend(
            {
                "article_id": article_id,
                "chunk_id": chunk.chunk_id,
                "text": chunk.embedding_text,
            }
            for chunk in article_chunks
        )
    return chunks


def evaluate(
    data: dict[str, Any],
    chunks: list[dict[str, str]],
    client: VLLMEmbeddingClient,
    *,
    batch_size: int = 4,
    pause_seconds: float = 0.25,
) -> dict[str, Any]:
    if batch_size < 1 or pause_seconds < 0:
        raise ValueError("Batch size must be positive and pause must be non-negative")
    vectors = []
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        result = client.embed_texts([chunk["text"] for chunk in batch], role="passage")
        if len(result) != len(batch):
            raise RuntimeError("Embedding service returned an incomplete batch")
        vectors.extend(result)
        if pause_seconds:
            time.sleep(pause_seconds)

    rankings: dict[str, list[dict[str, object]]] = {}
    for query in data["queries"]:
        query_vectors = client.embed_texts([query["text"]], role="query")
        if len(query_vectors) != 1:
            raise RuntimeError(f"Missing query embedding for {query['query_id']}")
        rankings[query["query_id"]] = score_articles(query_vectors[0], chunks, vectors)
        if pause_seconds:
            time.sleep(pause_seconds)

    evaluation_ids = {
        query_id
        for query_id, partition in data["query_partitions"].items()
        if partition == "evaluation"
    }
    evaluation_rankings = {
        query_id: [str(item["article_id"]) for item in ranking]
        for query_id, ranking in rankings.items()
        if query_id in evaluation_ids
    }
    metrics = ranking_metrics_by_review_status(
        evaluation_rankings,
        [row for row in data["judgments"] if row["query_id"] in evaluation_ids],
        len(data["articles"]),
        {query_id: "evaluation" for query_id in evaluation_ids},
    )
    return {
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "snapshot_id": data["snapshot_id"],
        "article_count": len(data["articles"]),
        "chunk_count": len(chunks),
        "query_count": len(data["queries"]),
        "configuration": {
            "model": client.config.model,
            "model_revision": "not established by the model-list endpoint",
            "dimensions": client.config.dims,
            "input_format": client.config.input_format,
            "document_batch_size": batch_size,
            "pause_seconds": pause_seconds,
            "chunker": "rag.chunking.chunk_markdown_article defaults",
            "preprocessing": "clean_markdown_body on snapshot Markdown",
            "aggregation": "maximum cosine similarity per article",
            "ranking_partition": "evaluation only",
            "judgments": "AI-only",
        },
        "limitations": [
            "Offline exact cosine similarity, not Elasticsearch HNSW or the production retrieval pipeline.",
            "Snapshot Markdown is cleaned directly; production Parquet, live-blog splitting and ingestion exclusions are not reproduced.",
            "The deployed model revision and runtime settings are not verified by this run.",
            "Evaluation judgments are AI-only and the evaluation set is small.",
        ],
        "metrics": metrics,
        "rankings": rankings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite {args.output}")

    data = load_benchmark_data()
    chunks = prepare_chunks(data["articles"])
    config = EmbeddingConfig(
        base_url="http://127.0.0.1:8000/v1",
        dims=1024,
        batch_size=4,
        max_retries=1,
    )
    client = VLLMEmbeddingClient(config)
    result = evaluate(data, chunks, client)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, indent=2, allow_nan=False)
        output.write("\n")
    print(f"Completed {result['chunk_count']} chunks; results: {args.output}")


if __name__ == "__main__":
    main()
