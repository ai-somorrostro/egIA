"""End-to-end RAG evaluation runner computing Retrieval, BLEU/ROUGE, RAG Triad, and Abstention."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

import requests

from evaluation.e2e.metrics import (
    classify_error_type,
    compute_bleu,
    compute_retrieval_metrics,
    compute_rouge,
    evaluate_human_eval_csv,
    is_abstention_text,
    score_rag_triad,
)

DEFAULT_GOLD_PATH = Path(__file__).resolve().parents[1] / "dataset" / "gold_e2e.jsonl"
DEFAULT_HUMAN_EVAL_PATH = Path(__file__).resolve().parents[1] / "dataset" / "human_eval.csv"
DEFAULT_RESULTS_DIR = Path(__file__).resolve().parents[1] / "results"


def load_gold_dataset(path: Path = DEFAULT_GOLD_PATH) -> list[dict[str, Any]]:
    """Load JSONL gold evaluation items."""
    items: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw:
            continue
        items.append(json.loads(raw))
    return items


def _mean(values: Sequence[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def evaluate_predictions(
    gold_items: Sequence[Mapping_or_dict],  # type: ignore[name-defined]
    predictions_by_id: dict[str, dict[str, Any]],
    *,
    k: int = 5,
    judge_fn: Callable[[str, str, Sequence[str]], dict[str, float]] | None = None,
    human_eval_csv: Path | None = None,
) -> dict[str, Any]:
    """Evaluate predictions against ``gold_items`` across Retrieval, BLEU/ROUGE, RAG Triad, and Abstention."""
    rows: list[dict[str, Any]] = []
    error_counts: dict[str, int] = {}

    retrieval_recalls: list[float] = []
    retrieval_mrrs: list[float] = []
    retrieval_ndcgs: list[float] = []
    retrieval_hits: list[float] = []

    bleus: list[float] = []
    rouge1s: list[float] = []
    rouge2s: list[float] = []
    rougeLs: list[float] = []

    faithfulness_scores: list[float] = []
    answer_rel_scores: list[float] = []
    context_rel_scores: list[float] = []

    unanswerable_total = 0
    unanswerable_abstained = 0
    answerable_total = 0
    answerable_abstained = 0

    for item in gold_items:
        qid = str(item["id"])
        pred = predictions_by_id.get(qid, {})
        answer = str(pred.get("answer") or pred.get("consensus_summary") or "")
        abstained = bool(pred.get("abstained")) or is_abstention_text(answer) or not bool(pred.get("found", True))
        retrieved_ids = [str(aid) for aid in (pred.get("retrieved_article_ids") or [])]
        contexts = [str(c) for c in (pred.get("contexts") or [])]

        expected_unanswerable = bool(item.get("unanswerable", False))
        rel_ids = {str(aid) for aid in (item.get("relevant_article_ids") or [])}

        if expected_unanswerable:
            unanswerable_total += 1
            if abstained:
                unanswerable_abstained += 1
        else:
            answerable_total += 1
            if abstained:
                answerable_abstained += 1

        if rel_ids:
            ret_m = compute_retrieval_metrics(retrieved_ids, rel_ids, k=k)
            retrieval_recalls.append(ret_m["recall_at_k"])
            retrieval_mrrs.append(ret_m["mrr"])
            retrieval_ndcgs.append(ret_m["ndcg_at_k"])
            retrieval_hits.append(ret_m["hit_rate"])
        else:
            ret_m = {"recall_at_k": 1.0 if (expected_unanswerable and abstained) else 0.0, "mrr": 0.0, "ndcg_at_k": 0.0, "hit_rate": 0.0}

        ref_answer = str(item.get("reference_answer") or "")
        bleu = compute_bleu(ref_answer, answer)
        rouge = compute_rouge(ref_answer, answer)
        if not expected_unanswerable:
            bleus.append(bleu)
            rouge1s.append(rouge["rouge1"])
            rouge2s.append(rouge["rouge2"])
            rougeLs.append(rouge["rougeL"])

        triad = score_rag_triad(
            question=str(item["question"]),
            answer=answer,
            contexts=contexts,
            abstained=abstained,
            expected_unanswerable=expected_unanswerable,
            judge_fn=judge_fn,
        )
        faithfulness_scores.append(triad["faithfulness"])
        answer_rel_scores.append(triad["answer_relevance"])
        context_rel_scores.append(triad["context_relevance"])

        err_cat = classify_error_type(
            expected_unanswerable=expected_unanswerable,
            abstained=abstained,
            recall_at_k=ret_m["recall_at_k"] if rel_ids else (1.0 if retrieved_ids or expected_unanswerable else 0.0),
            faithfulness=triad["faithfulness"],
            answer_relevance=triad["answer_relevance"],
        )
        error_counts[err_cat] = error_counts.get(err_cat, 0) + 1

        rows.append(
            {
                "id": qid,
                "type": item.get("type", "factual"),
                "unanswerable": expected_unanswerable,
                "abstained": abstained,
                "recall_at_k": ret_m["recall_at_k"],
                "mrr": ret_m["mrr"],
                "ndcg_at_k": ret_m["ndcg_at_k"],
                "bleu": bleu,
                "rouge1": rouge["rouge1"],
                "rouge2": rouge["rouge2"],
                "rougeL": rouge["rougeL"],
                "faithfulness": triad["faithfulness"],
                "answer_relevance": triad["answer_relevance"],
                "context_relevance": triad["context_relevance"],
                "error_category": err_cat,
            }
        )

    total = len(gold_items)
    abstention_accuracy = (
        round((unanswerable_abstained + (answerable_total - answerable_abstained)) / total, 4)
        if total
        else 0.0
    )

    summary: dict[str, Any] = {
        "total_items": total,
        "answerable_items": answerable_total,
        "unanswerable_items": unanswerable_total,
        "retrieval": {
            "evaluated_with_article_ids": len(retrieval_recalls),
            f"recall_at_{k}": _mean(retrieval_recalls),
            "mrr": _mean(retrieval_mrrs),
            f"ndcg_at_{k}": _mean(retrieval_ndcgs),
            f"hit_rate_at_{k}": _mean(retrieval_hits),
        },
        "generation": {
            "bleu": _mean(bleus),
            "rouge1": _mean(rouge1s),
            "rouge2": _mean(rouge2s),
            "rougeL": _mean(rougeLs),
        },
        "rag_triad": {
            "faithfulness": _mean(faithfulness_scores),
            "answer_relevance": _mean(answer_rel_scores),
            "context_relevance": _mean(context_rel_scores),
        },
        "abstention": {
            "true_abstention_rate": round(unanswerable_abstained / unanswerable_total, 4) if unanswerable_total else 0.0,
            "false_abstention_rate": round(answerable_abstained / answerable_total, 4) if answerable_total else 0.0,
            "abstention_accuracy": abstention_accuracy,
        },
        "error_taxonomy": error_counts,
        "per_item": rows,
    }
    if human_eval_csv is not None and human_eval_csv.exists():
        summary["human_eval"] = evaluate_human_eval_csv(human_eval_csv)
    return summary


def compare_before_after(
    baseline: dict[str, Any],
    improved: dict[str, Any],
) -> dict[str, dict[str, float]]:
    """Compute metric deltas between baseline and improved E2E evaluation runs."""
    pairs = [
        ("generation.bleu", baseline["generation"]["bleu"], improved["generation"]["bleu"]),
        ("generation.rouge1", baseline["generation"]["rouge1"], improved["generation"]["rouge1"]),
        ("generation.rouge2", baseline["generation"]["rouge2"], improved["generation"]["rouge2"]),
        ("generation.rougeL", baseline["generation"]["rougeL"], improved["generation"]["rougeL"]),
        ("rag_triad.faithfulness", baseline["rag_triad"]["faithfulness"], improved["rag_triad"]["faithfulness"]),
        ("rag_triad.answer_relevance", baseline["rag_triad"]["answer_relevance"], improved["rag_triad"]["answer_relevance"]),
        ("rag_triad.context_relevance", baseline["rag_triad"]["context_relevance"], improved["rag_triad"]["context_relevance"]),
        ("abstention.true_abstention_rate", baseline["abstention"]["true_abstention_rate"], improved["abstention"]["true_abstention_rate"]),
        ("abstention.abstention_accuracy", baseline["abstention"]["abstention_accuracy"], improved["abstention"]["abstention_accuracy"]),
    ]
    return {
        name: {
            "before": round(float(b), 4),
            "after": round(float(a), 4),
            "delta": round(float(a) - float(b), 4),
        }
        for name, b, a in pairs
    }


def query_api_for_gold(
    api_url: str,
    gold_items: Sequence[dict[str, Any]],
    *,
    timeout: float = 60.0,
    similarity_threshold: float | None = None,
) -> dict[str, dict[str, Any]]:
    """Query the live ``/api/v1/query`` endpoint for every item in ``gold_items``."""
    predictions: dict[str, dict[str, Any]] = {}
    session = requests.Session()
    for item in gold_items:
        payload: dict[str, Any] = {
            "question": item["question"],
            "include_fact_check": False,
        }
        if similarity_threshold is not None:
            payload["similarity_threshold"] = similarity_threshold
        resp = session.post(api_url, json=payload, timeout=timeout)
        resp.raise_for_status()
        body = resp.json()
        sources = body.get("sources") or []
        predictions[str(item["id"])] = {
            "found": body.get("found", False),
            "abstained": body.get("abstained", False),
            "answer": body.get("consensus_summary") or body.get("answer") or "",
            "retrieved_article_ids": [s.get("article_id") for s in sources if s.get("article_id")],
            "contexts": [
                " ".join(c.get("chunk_text", "") for c in (s.get("chunks") or [])) or s.get("snippet", "")
                for s in sources
            ],
        }
    return predictions


def save_evaluation_artifacts(
    summary: dict[str, Any],
    *,
    output_dir: Path = DEFAULT_RESULTS_DIR,
) -> tuple[Path, Path]:
    """Write ``results.csv`` and ``summary.json`` into ``output_dir/e2e_<timestamp>/``."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = output_dir / f"e2e_{stamp}"
    run_dir.mkdir(parents=True, exist_ok=True)
    csv_path = run_dir / "results.csv"
    json_path = run_dir / "summary.json"

    rows = summary.get("per_item") or []
    if rows:
        fieldnames = list(rows[0].keys())
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return csv_path, json_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run egIA end-to-end RAG evaluation.")
    parser.add_argument("--gold-path", type=Path, default=DEFAULT_GOLD_PATH)
    parser.add_argument("--human-eval-csv", type=Path, default=DEFAULT_HUMAN_EVAL_PATH)
    parser.add_argument("--api-url", default="http://127.0.0.1:8080/api/v1/query")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--similarity-threshold", type=float, default=None)
    args = parser.parse_args(argv)

    gold_items = load_gold_dataset(args.gold_path)
    preds = query_api_for_gold(
        args.api_url,
        gold_items,
        similarity_threshold=args.similarity_threshold,
    )
    summary = evaluate_predictions(
        gold_items,
        preds,
        k=args.top_k,
        human_eval_csv=args.human_eval_csv,
    )
    csv_path, json_path = save_evaluation_artifacts(summary, output_dir=args.output_dir)
    summary["csv_path"] = str(csv_path)
    summary["json_path"] = str(json_path)
    print(json.dumps({k: v for k, v in summary.items() if k != "per_item"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
