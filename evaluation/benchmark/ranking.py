"""Deterministic recency-first ranking with lexical diversity."""

from __future__ import annotations

import re
from datetime import date
from collections.abc import Mapping, Sequence


def editorial_day(article: Mapping[str, object]) -> date | None:
    dates = article.get("dates")
    if not isinstance(dates, Mapping):
        return None
    editorial = dates.get("editorial")
    if not isinstance(editorial, Mapping):
        return None
    normalized = editorial.get("normalized")
    precision = editorial.get("precision")
    if not isinstance(normalized, str) or precision == "unknown":
        return None
    match = re.match(r"^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", normalized)
    if not match:
        return None
    year, month, day = match.groups()
    try:
        return date(int(year), int(month or 1), int(day or 1))
    except ValueError:
        return None


def _terms(text: str) -> set[str]:
    return {
        term.casefold()
        for term in re.findall(r"[^\W_]{3,}", text, flags=re.UNICODE)
    }


def _jaccard(left: set[str], right: set[str]) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def rank_candidates(
    candidates: Sequence[Mapping[str, object]],
    articles_by_id: Mapping[str, Mapping[str, object]],
) -> list[dict[str, object]]:
    """Keep dated articles ahead of undated ones; diversify within each group."""
    by_id: dict[str, dict[str, object]] = {}
    for candidate in candidates:
        article_id = candidate.get("article_id")
        if not isinstance(article_id, str) or article_id not in articles_by_id:
            raise ValueError(f"Candidate references unknown article: {article_id}")
        if article_id in by_id:
            raise ValueError(f"Duplicate candidate article: {article_id}")
        by_id[article_id] = dict(candidate)

    dated: list[str] = []
    undated: list[str] = []
    for article_id in by_id:
        (dated if editorial_day(articles_by_id[article_id]) else undated).append(article_id)
    dated.sort(
        key=lambda article_id: (
            -editorial_day(articles_by_id[article_id]).toordinal(),  # type: ignore[union-attr]
            article_id,
        )
    )
    undated.sort()

    ordered: list[str] = []
    for group in (dated, undated):
        if not group:
            continue
        remaining = list(group)
        first = remaining.pop(0)
        ordered.append(first)
        selected_terms = [_terms(str(articles_by_id[first].get("text", "")))]

        while remaining:
            def diversity_key(article_id: str) -> tuple[float, int, str]:
                terms = _terms(str(articles_by_id[article_id].get("text", "")))
                redundancy = max((_jaccard(terms, prior) for prior in selected_terms), default=0.0)
                day = editorial_day(articles_by_id[article_id])
                recency = day.toordinal() if day else 0
                return (redundancy, -recency, article_id)

            next_id = min(remaining, key=diversity_key)
            remaining.remove(next_id)
            ordered.append(next_id)
            selected_terms.append(_terms(str(articles_by_id[next_id].get("text", ""))))

    return [by_id[article_id] for article_id in ordered]
