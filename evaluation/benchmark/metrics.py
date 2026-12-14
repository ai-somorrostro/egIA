"""Ranking, coverage, currentness, and abstention metrics."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence

from evaluation.benchmark.ranking import editorial_day

REVIEW_STATUSES = ("human_reviewed", "ai_reviewed", "unreviewed")


def _ranking_metrics(ranked_ids: Sequence[str], relevant_ids: set[str]) -> dict[str, float | int]:
    positions = {
        article_id: index
        for index, article_id in enumerate(ranked_ids, start=1)
    }
    relevant_positions = sorted(
        positions[article_id] for article_id in relevant_ids if article_id in positions
    )
    recall5 = sum(position <= 5 for position in relevant_positions) / len(relevant_ids)
    recall10 = sum(position <= 10 for position in relevant_positions) / len(relevant_ids)
    reciprocal_rank = 1 / relevant_positions[0] if relevant_positions else 0.0
    dcg = sum(1 / math.log2(position + 1) for position in relevant_positions if position <= 10)
    ideal_count = min(len(relevant_ids), 10)
    ideal_dcg = sum(1 / math.log2(position + 1) for position in range(1, ideal_count + 1))
    ndcg10 = dcg / ideal_dcg if ideal_dcg else 0.0
    return {
        "recall_at_5": recall5,
        "recall_at_10": recall10,
        "mrr": reciprocal_rank,
        "ndcg_at_10": ndcg10,
        "relevant_count": len(relevant_ids),
        "relevant_retrieved": len(relevant_positions),
    }


def ranking_metrics_by_review_status(
    ranked_by_query: Mapping[str, Sequence[str]],
    judgments: Sequence[Mapping[str, object]],
    all_article_count: int,
    query_partitions: Mapping[str, str],
) -> dict[str, object]:
    judgments_by_query_status: dict[tuple[str, str], list[Mapping[str, object]]] = defaultdict(list)
    for judgment in judgments:
        query_id = judgment.get("query_id")
        status = judgment.get("review_status")
        if isinstance(query_id, str) and status in REVIEW_STATUSES:
            judgments_by_query_status[(query_id, str(status))].append(judgment)

    results: dict[str, object] = {}
    for status in REVIEW_STATUSES:
        per_query: dict[str, object] = {}
        accumulators: dict[str, list[float]] = {
            "recall_at_5": [],
            "recall_at_10": [],
            "mrr": [],
            "ndcg_at_10": [],
        }
        judged_pairs = 0
        positive_pairs = 0
        eligible_queries = 0
        for query_id, ranked_ids in ranked_by_query.items():
            status_rows = judgments_by_query_status.get((query_id, status), [])
            judged = [
                row for row in status_rows if row.get("relevance") in {0, 1}
            ]
            relevant = {
                str(row["article_id"])
                for row in judged
                if row.get("relevance") == 1 and isinstance(row.get("article_id"), str)
            }
            pair_count = len(status_rows) if status == "unreviewed" else len(judged)
            judged_pairs += pair_count
            positive_pairs += len(relevant)
            metrics = None
            if status != "unreviewed" and relevant:
                metrics = _ranking_metrics(ranked_ids, relevant)
                eligible_queries += 1
                for key in accumulators:
                    accumulators[key].append(float(metrics[key]))
            per_query[query_id] = {
                "partition": query_partitions.get(query_id, "unknown"),
                "judged_pair_count": pair_count,
                "unjudged_pair_count": max(0, all_article_count - pair_count),
                "relevant_count": len(relevant),
                "metrics": metrics,
            }

        aggregate = {
            key: (sum(values) / len(values) if values else None)
            for key, values in accumulators.items()
        }
        results[status] = {
            "judged_pair_count": judged_pairs,
            "positive_pair_count": positive_pairs,
            "coverage": judged_pairs / (len(ranked_by_query) * all_article_count)
            if ranked_by_query and all_article_count
            else 0.0,
            "queries_with_relevant_judgments": eligible_queries,
            "macro_metrics_over_queries_with_relevant_judgments": aggregate,
            "per_query": per_query,
        }
    return results


def query_quality_metrics(
    query_id: str,
    ranked_ids: Sequence[str],
    candidates_before_ranking: Sequence[str],
    judgments: Sequence[Mapping[str, object]],
    articles_by_id: Mapping[str, Mapping[str, object]],
    expected_article_ids: set[str],
    top_k: int = 10,
) -> dict[str, object]:
    query_judgments = [
        row for row in judgments if row.get("query_id") == query_id
    ]
    positions = {
        article_id: index for index, article_id in enumerate(ranked_ids, start=1)
    }
    candidate_ids = set(candidates_before_ranking)
    top_ids = set(ranked_ids[:top_k])
    by_review_status: dict[str, object] = {}
    for status in REVIEW_STATUSES:
        relevant = [
            row
            for row in query_judgments
            if row.get("review_status") == status
            and row.get("relevance") == 1
            and isinstance(row.get("article_id"), str)
        ]
        dated_relevant = [
            row
            for row in relevant
            if editorial_day(articles_by_id[str(row["article_id"])]) is not None
        ]
        latest_day = max(
            (
                editorial_day(articles_by_id[str(row["article_id"])])
                for row in dated_relevant
            ),
            default=None,
        )
        latest_ids = sorted(
            str(row["article_id"])
            for row in dated_relevant
            if editorial_day(articles_by_id[str(row["article_id"])]) == latest_day
        )
        latest_positions = [
            positions[article_id]
            for article_id in latest_ids
            if article_id in positions
        ]
        approaches_available = {
            approach
            for row in relevant
            for approach in row.get("approaches", [])
            if isinstance(approach, str)
        }
        approaches_covered = {
            approach
            for row in relevant
            if row.get("article_id") in top_ids
            for approach in row.get("approaches", [])
            if isinstance(approach, str)
        }
        sources_available = {
            source
            for row in relevant
            for source in articles_by_id[str(row["article_id"])].get("sources", [])
            if isinstance(source, str)
        }
        sources_covered = {
            source
            for row in relevant
            if row.get("article_id") in top_ids
            for source in articles_by_id[str(row["article_id"])].get("sources", [])
            if isinstance(source, str)
        }
        by_review_status[status] = {
            "relevant_judged_article_count": len(relevant),
            "latest_relevant_known_date": latest_day.isoformat() if latest_day else None,
            "latest_relevant_article_ids": latest_ids,
            "latest_relevant_recovered_before_ranking": any(
                article_id in candidate_ids for article_id in latest_ids
            ),
            "latest_relevant_positions_after_ranking": latest_positions,
            "latest_relevant_first_after_ranking": bool(latest_positions)
            and min(latest_positions) == 1,
            "approach_coverage": {
                "available": sorted(approaches_available),
                "covered_in_top_k": sorted(approaches_covered),
                "fraction": len(approaches_covered) / len(approaches_available)
                if approaches_available
                else None,
            },
            "source_coverage": {
                "available": sorted(sources_available),
                "covered_in_top_k": sorted(sources_covered),
                "fraction": len(sources_covered) / len(sources_available)
                if sources_available
                else None,
            },
        }
    ai_rows = [row for row in query_judgments if row.get("review_status") == "ai_reviewed"]
    ai_article_ids = {
        str(row["article_id"])
        for row in ai_rows
        if isinstance(row.get("article_id"), str)
    }
    ai_no_answer = (
        bool(expected_article_ids)
        and ai_article_ids == expected_article_ids
        and len(ai_rows) == len(expected_article_ids)
        and all(row.get("relevance") == 0 for row in ai_rows)
    )
    human_rows = [row for row in query_judgments if row.get("review_status") == "human_reviewed"]
    human_article_ids = {
        str(row["article_id"])
        for row in human_rows
        if isinstance(row.get("article_id"), str)
    }
    human_no_answer = (
        bool(expected_article_ids)
        and human_article_ids == expected_article_ids
        and len(human_rows) == len(expected_article_ids)
        and all(row.get("relevance") == 0 for row in human_rows)
    )
    return {
        "retrieved_candidate_count": len(candidates_before_ranking),
        "abstained": not candidates_before_ranking,
        "ai_reviewed_no_answer": ai_no_answer,
        "human_reviewed_no_answer": human_no_answer,
        "abstention_interpretation": (
            "sin_respuesta_segun_revision_automatica"
            if ai_no_answer and not candidates_before_ranking
            else None
        ),
        "by_review_status": by_review_status,
    }


def date_coverage(
    articles_by_id: Mapping[str, Mapping[str, object]],
) -> dict[str, int | float]:
    known = sum(editorial_day(article) is not None for article in articles_by_id.values())
    total = len(articles_by_id)
    return {
        "article_count": total,
        "known_editorial_date_count": known,
        "unknown_editorial_date_count": total - known,
        "unknown_editorial_date_fraction": (total - known) / total if total else 0.0,
    }
