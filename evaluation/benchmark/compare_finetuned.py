"""Compare the base and partial fine-tuned checkpoint on candidate validation judgments."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from evaluation.benchmark.metrics import ranking_metrics_by_review_status
from evaluation.benchmark.retrieval import score_articles
from evaluation.dataset.validate_training_pairs import validate_pairs, validate_passage_references
from evaluation.models.nemotron_training_config import MODEL_PATH, MODEL_REVISION, TRAINABLE
from evaluation.models.train_nemotron import _embed_batch


def validation_dataset(
    pairs: dict[str, Any], passages: dict[str, Any], extra_queries: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    chunks = [row for row in passages["passages"] if row["partition"] == "validation"]
    article_ids = {row["article_id"] for row in chunks}
    queries: dict[str, dict[str, Any]] = {}
    judgments: dict[tuple[str, str], int] = {}
    for pair in pairs["pairs"]:
        if pair.get("partition") != "validation":
            continue
        query_id = pair["query_id"]
        query = {"text": pair["query_text"], "article_id": pair["query_article_id"]}
        if query_id in queries and queries[query_id] != query:
            raise ValueError(f"Inconsistent validation query: {query_id}")
        if query["article_id"] not in article_ids:
            raise ValueError(f"Query article missing from validation corpus: {query_id}")
        queries[query_id] = query
        for key, relevance in (("positive_article_id", 1), ("negative_article_id", 0)):
            article_id = pair[key]
            if article_id not in article_ids or article_id == query["article_id"]:
                raise ValueError(f"Invalid validation judgment for {query_id}")
            judgment_key = (query_id, article_id)
            if judgment_key in judgments and judgments[judgment_key] != relevance:
                raise ValueError(f"Conflicting validation judgment for {query_id}")
            judgments[judgment_key] = relevance
    if not chunks or not queries:
        raise ValueError("Validation chunks and queries are required")
    chunks_by_id = {chunk["chunk_id"]: chunk for chunk in chunks}
    if len(chunks_by_id) != len(chunks):
        raise ValueError("Duplicate validation chunk IDs")
    for chunk in chunks:
        if hashlib.sha256(chunk["text"].encode("utf-8")).hexdigest() != chunk["text_sha256"]:
            raise ValueError(f"Corrupt validation chunk: {chunk['chunk_id']}")
    if extra_queries is not None:
        if (
            extra_queries.get("schema_version") != 1
            or extra_queries.get("inventory_records_sha256") != pairs["inventory_records_sha256"]
            or not isinstance(extra_queries.get("queries"), list)
        ):
            raise ValueError("Additional queries do not match the candidate inventory")
        for item in extra_queries["queries"]:
            query_id, text = item["query_id"], item["query_text"]
            article_id, chunk_id = item["positive_article_id"], item["evidence_chunk_id"]
            chunk = chunks_by_id.get(chunk_id)
            if (
                not isinstance(query_id, str) or not query_id.strip()
                or query_id in queries
                or not isinstance(text, str) or not text.strip()
                or not isinstance(item.get("evidence"), str) or not item["evidence"].strip()
                or item.get("label_status") != "assistant_candidate_not_human_confirmed"
                or chunk is None or chunk["article_id"] != article_id
                or item.get("evidence_text_sha256") != chunk["text_sha256"]
            ):
                raise ValueError(f"Invalid additional query or evidence: {query_id}")
            queries[query_id] = {"text": text, "article_id": None}
            judgments[(query_id, article_id)] = 1
    rows = [
        {"query_id": query_id, "article_id": article_id, "relevance": relevance,
         "review_status": "ai_reviewed"}
        for (query_id, article_id), relevance in sorted(judgments.items())
    ]
    return queries, chunks, rows


def evaluate_vectors(
    queries: dict[str, dict[str, Any]],
    chunks: list[dict[str, Any]],
    judgments: list[dict[str, Any]],
    query_vectors: dict[str, list[float]],
    chunk_vectors: list[list[float]],
) -> dict[str, Any]:
    article_ids = {chunk["article_id"] for chunk in chunks}
    rankings = {}
    for query_id, query in queries.items():
        scores = score_articles(query_vectors[query_id], chunks, chunk_vectors)
        rankings[query_id] = [
            row["article_id"] for row in scores if row["article_id"] != query["article_id"]
        ]
    per_query = {}
    for query_id, ranking in rankings.items():
        result = ranking_metrics_by_review_status(
            {query_id: ranking}, judgments, len(ranking), {query_id: "validation"},
        )["ai_reviewed"]
        per_query[query_id] = result["per_query"][query_id]
    metrics_names = ("recall_at_5", "recall_at_10", "mrr", "ndcg_at_10")
    if any(row["metrics"] is None for row in per_query.values()):
        raise ValueError("Every query must have a known positive")
    def average(query_ids: list[str]) -> dict[str, float] | None:
        if not query_ids:
            return None
        return {
            key: sum(per_query[qid]["metrics"][key] for qid in query_ids) / len(query_ids)
            for key in metrics_names
        }

    aggregate = average(list(per_query))
    judged = {(j["query_id"], j["article_id"]) for j in judgments}
    top10_count = sum(len(ranking[:10]) for ranking in rankings.values())
    top10_judged = sum(
        (query_id, article_id) in judged
        for query_id, ranking in rankings.items() for article_id in ranking[:10]
    )
    return {
        "known_relevant_metrics": aggregate,
        "metrics_by_query_type": {
            "cross_article_event": average([qid for qid, q in queries.items() if q["article_id"] is not None]),
            "source_article_question": average([qid for qid, q in queries.items() if q["article_id"] is None]),
        },
        "judgment_coverage": len(judged) / sum(len(ranking) for ranking in rankings.values()),
        "judged_pairs": len(judged),
        "known_positive_pairs": sum(j["relevance"] == 1 for j in judgments),
        "top10_judged": top10_judged,
        "top10_results": top10_count,
        "per_query": per_query,
        "ranked_article_ids": rankings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("inventory", "review", "pairs", "passages", "checkpoint", "output"):
        parser.add_argument(f"--{argument}", type=Path, required=True)
    parser.add_argument("--extra-queries", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite {args.output}")
    paths = (args.inventory, args.review, args.pairs, args.passages)
    inventory, review, pairs, passages = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    validate_pairs(inventory, review, pairs)
    validate_passage_references(pairs, passages)
    extra = json.loads(args.extra_queries.read_text(encoding="utf-8")) if args.extra_queries else None
    queries, chunks, judgments = validation_dataset(pairs, passages, extra)

    import torch
    import torch.nn.functional as functional
    from safetensors import safe_open
    from safetensors.torch import load_file
    from transformers import AutoModel, AutoProcessor

    if not torch.cuda.is_available():
        raise RuntimeError("Comparison requires an available CUDA GPU")
    free, _ = torch.cuda.mem_get_info()
    if free < 34_000 * 1024**2:
        raise RuntimeError(f"Insufficient free GPU memory for comparison: {free // 1024**2} MiB")
    with safe_open(str(args.checkpoint), framework="pt", device="cpu") as file:
        metadata = file.metadata()
    if not metadata or (
        metadata.get("base_revision") != MODEL_REVISION
        or metadata.get("input_format") != "prefix"
        or metadata.get("dimensions") != "1024"
        or metadata.get("pooling_activation") != "identity"
        or metadata.get("pairs_sha256") != hashlib.sha256(args.pairs.read_bytes()).hexdigest()
        or metadata.get("passages_sha256") != hashlib.sha256(args.passages.read_bytes()).hexdigest()
    ):
        raise ValueError("Checkpoint metadata does not match the model and data")
    weights = load_file(str(args.checkpoint))
    if set(weights) != TRAINABLE:
        raise ValueError("Unexpected checkpoint parameter names")
    tokenizer = AutoProcessor.from_pretrained(str(MODEL_PATH), local_files_only=True).tokenizer
    model = AutoModel.from_pretrained(
        str(MODEL_PATH), dtype=torch.bfloat16, local_files_only=True, attn_implementation="eager",
    ).to("cuda").eval()

    def run() -> dict[str, Any]:
        def encode(role: str, text: str) -> list[float]:
            return _embed_batch(
                model, tokenizer, [text], role=role, input_format="prefix",
                max_length=1024, dimensions=1024, pooling_activation="identity",
                device="cuda", torch=torch, functional=functional,
            )[0].cpu().tolist()

        with torch.inference_mode():
            query_vectors = {qid: encode("query", query["text"]) for qid, query in queries.items()}
            chunk_vectors = [encode("passage", chunk["text"]) for chunk in chunks]
        return evaluate_vectors(queries, chunks, judgments, query_vectors, chunk_vectors)

    base = run()
    parameters = dict(model.named_parameters())
    with torch.no_grad():
        for name in sorted(TRAINABLE):
            parameter = parameters.get(name)
            if parameter is None or parameter.shape != weights[name].shape:
                raise ValueError(f"Checkpoint parameter incompatible: {name}")
            if torch.equal(parameter.cpu(), weights[name]):
                raise ValueError(f"Checkpoint parameter was not changed: {name}")
            parameter.copy_(weights[name].to(device=parameter.device, dtype=parameter.dtype))
    fine_tuned = run()
    result = {
        "schema_version": 1,
        "partition": "validation",
        "model_revision": MODEL_REVISION,
        "checkpoint_sha256": hashlib.sha256(args.checkpoint.read_bytes()).hexdigest(),
        "pairs_sha256": hashlib.sha256(args.pairs.read_bytes()).hexdigest(),
        "passages_sha256": hashlib.sha256(args.passages.read_bytes()).hexdigest(),
        "extra_queries_sha256": hashlib.sha256(args.extra_queries.read_bytes()).hexdigest()
        if args.extra_queries else None,
        "article_count": len({chunk["article_id"] for chunk in chunks}),
        "chunk_count": len(chunks),
        "query_count": len(queries),
        "events": len(
            {p["event_id"] for p in pairs["pairs"] if p.get("partition") == "validation"}
            | {
                chunk["event_id"] for chunk in chunks
                if extra and chunk["chunk_id"] in {q["evidence_chunk_id"] for q in extra["queries"]}
            }
        ),
        "configuration": {
            "dimensions": 1024, "input_format": "prefix", "max_length": 1024,
            "pooling": "mean_identity_l2", "article_score": "max_chunk_cosine",
            "query_article_excluded": "original event-title queries only",
            "label_provenance": "AI candidate, not human approved",
        },
        "limitations": [
            "Only known candidate positives are treated as relevant; unjudged articles remain unjudged and occupy ranking positions.",
            "Recall and nDCG use incomplete candidate judgments and do not measure true full-corpus recall or quality.",
            "Small validation set and candidate events; no independent prospective test.",
            "Additional queries identify their own source article as a positive; original queries exclude their source article.",
            "Offline exact cosine comparison, not production-service parity or full retrieval pipeline.",
        ],
        "base": base,
        "fine_tuned": fine_tuned,
    }
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")
    print(json.dumps({
        "output": str(args.output), "article_count": result["article_count"],
        "chunk_count": result["chunk_count"], "query_count": result["query_count"],
        "base": base["known_relevant_metrics"], "fine_tuned": fine_tuned["known_relevant_metrics"],
        "judgment_coverage": base["judgment_coverage"],
    }))


if __name__ == "__main__":
    main()
