"""Cosine retrieval and calibration utilities."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence


class CalibrationError(ValueError):
    """Raised when calibration labels cannot determine a threshold."""


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        raise ValueError("Cosine vectors must have the same non-zero dimension")
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not math.isclose(left_norm, 1.0, rel_tol=1e-3, abs_tol=1e-3):
        raise ValueError("Left embedding is not L2-normalized")
    if not math.isclose(right_norm, 1.0, rel_tol=1e-3, abs_tol=1e-3):
        raise ValueError("Right embedding is not L2-normalized")
    return sum(a * b for a, b in zip(left, right))


def score_articles(
    query_vector: Sequence[float],
    chunks: Sequence[Mapping[str, object]],
    chunk_vectors: Sequence[Sequence[float]],
) -> list[dict[str, object]]:
    if len(chunks) != len(chunk_vectors):
        raise ValueError("Each chunk must have exactly one embedding")
    scores_by_article: dict[str, float] = {}
    seen_chunks: set[str] = set()
    for chunk, vector in zip(chunks, chunk_vectors):
        article_id = chunk.get("article_id")
        chunk_id = chunk.get("chunk_id")
        if not isinstance(article_id, str) or not isinstance(chunk_id, str):
            raise ValueError("Each chunk must identify its article and chunk")
        if chunk_id in seen_chunks:
            raise ValueError(f"Duplicate chunk id: {chunk_id}")
        seen_chunks.add(chunk_id)
        score = cosine_similarity(query_vector, vector)
        scores_by_article[article_id] = max(scores_by_article.get(article_id, -1.0), score)
    return [
        {"article_id": article_id, "score": score}
        for article_id, score in sorted(
            scores_by_article.items(), key=lambda item: (-item[1], item[0])
        )
    ]


def calibrate_threshold(
    scores_by_query: Mapping[str, Mapping[str, float]],
    judgments: Sequence[Mapping[str, object]],
    calibration_query_ids: set[str],
) -> dict[str, object]:
    """Choose the highest threshold among those maximizing calibration F1."""
    labeled: list[tuple[float, int]] = []
    for judgment in judgments:
        query_id = judgment.get("query_id")
        if query_id not in calibration_query_ids:
            continue
        status = judgment.get("review_status")
        relevance = judgment.get("relevance")
        article_id = judgment.get("article_id")
        if status not in {"human_reviewed", "ai_reviewed"}:
            continue
        if relevance not in {0, 1} or not isinstance(article_id, str):
            continue
        query_scores = scores_by_query.get(str(query_id))
        if query_scores is None or article_id not in query_scores:
            raise ValueError(f"Missing calibration score for {query_id}/{article_id}")
        labeled.append((float(query_scores[article_id]), int(relevance)))

    positive_count = sum(relevance for _, relevance in labeled)
    if not labeled or positive_count == 0:
        raise CalibrationError(
            "Calibration requires at least one reviewed relevant article"
        )

    thresholds = sorted({score for score, _ in labeled}, reverse=True)
    best_f1 = -1.0
    best_threshold: float | None = None
    best_counts: tuple[int, int, int] | None = None
    for threshold in thresholds:
        true_positive = sum(
            relevance == 1 and score >= threshold for score, relevance in labeled
        )
        false_positive = sum(
            relevance == 0 and score >= threshold for score, relevance in labeled
        )
        false_negative = positive_count - true_positive
        denominator = 2 * true_positive + false_positive + false_negative
        f1 = 2 * true_positive / denominator if denominator else 0.0
        if f1 > best_f1 or (
            math.isclose(f1, best_f1) and (best_threshold is None or threshold > best_threshold)
        ):
            best_f1 = f1
            best_threshold = threshold
            best_counts = true_positive, false_positive, false_negative

    assert best_threshold is not None and best_counts is not None
    return {
        "threshold": best_threshold,
        "objective": "micro_f1",
        "f1": best_f1,
        "calibration_query_ids": sorted(calibration_query_ids),
        "reviewed_pair_count": len(labeled),
        "positive_pair_count": positive_count,
        "true_positive": best_counts[0],
        "false_positive": best_counts[1],
        "false_negative": best_counts[2],
        "review_statuses_used": sorted(
            {
                str(judgment["review_status"])
                for judgment in judgments
                if judgment.get("query_id") in calibration_query_ids
                and judgment.get("review_status") in {"human_reviewed", "ai_reviewed"}
                and judgment.get("relevance") in {0, 1}
            }
        ),
    }


def filter_candidates(
    ranked_scores: Sequence[Mapping[str, object]], threshold: float
) -> list[dict[str, object]]:
    return [
        {"article_id": str(item["article_id"]), "score": float(item["score"])}
        for item in ranked_scores
        if float(item["score"]) >= threshold
    ]
