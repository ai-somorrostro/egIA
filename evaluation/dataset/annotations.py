"""Types and validation for benchmark queries, events, approaches, and judgments."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal, NotRequired, TypedDict

REVIEW_PROVENANCE_FIELDS = (
    "assistant",
    "model_version",
    "prompt_version",
    "prompt_sha256",
    "snapshot_id",
)


class Event(TypedDict):
    event_id: str
    title: str
    partition: Literal["calibration", "evaluation"]


class Query(TypedDict):
    query_id: str
    event_id: str
    text: str
    expected_answer: NotRequired[str]
    relevance_rubric: NotRequired[str]


class Approach(TypedDict):
    approach_id: str
    label: str


class Judgment(TypedDict):
    query_id: str
    article_id: str
    relevance: int | None
    approaches: list[str]
    review_status: Literal["human_reviewed", "ai_reviewed", "unreviewed"]
    review_provenance: NotRequired[dict[str, str]]


class JudgmentProposal(TypedDict):
    query_id: str
    article_id: str
    proposed_relevance: int
    proposed_approaches: list[str]
    evidence: list[dict[str, str]]
    human_review: dict[str, object] | None
    ai_review: NotRequired[dict[str, object] | None]


class AnnotationValidationError(ValueError):
    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = tuple(errors)
        super().__init__("Invalid annotation data:\n- " + "\n- ".join(self.errors))


def _validate_review_provenance(
    provenance: object,
    *,
    label: str,
    errors: list[str],
) -> bool:
    if not isinstance(provenance, Mapping):
        errors.append(f"{label} must be an object")
        return False
    valid = True
    for field in REVIEW_PROVENANCE_FIELDS:
        value = provenance.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{label} {field} must be a non-empty string")
            valid = False
    return valid


def _validate_review_record(
    review: Mapping[str, object],
    *,
    label: str,
    proposal: Mapping[str, object],
    approach_records: Mapping[str, Mapping[str, object]],
    errors: list[str],
) -> None:
    decision = review.get("decision")
    if not isinstance(decision, str) or decision not in {"accept", "correct"}:
        errors.append(f"{label} has an invalid decision")
    reviewer = review.get("reviewer")
    if not isinstance(reviewer, str) or not reviewer.strip():
        errors.append(f"{label} reviewer must be identified")
    relevance = review.get("relevance")
    if (
        not isinstance(relevance, int)
        or isinstance(relevance, bool)
        or relevance not in {0, 1}
    ):
        errors.append(f"{label} relevance must be 0 or 1")
    approaches = review.get("approaches")
    if not isinstance(approaches, list) or not all(
        isinstance(value, str) for value in approaches
    ):
        errors.append(f"{label} approaches must be a list of strings")
        approaches = []
    if len(set(approaches)) != len(approaches):
        errors.append(f"{label} approaches contains duplicates")
    for approach_id in approaches:
        if approach_id not in approach_records:
            errors.append(f"{label} references unknown approach: {approach_id}")
    if relevance == 0 and approaches:
        errors.append(f"{label} for a non-relevant article must not have approaches")
    elif relevance == 1 and not approaches:
        errors.append(f"{label} for a relevant article must have an approach")
    if decision == "accept" and (
        relevance != proposal.get("proposed_relevance")
        or approaches != proposal.get("proposed_approaches")
    ):
        errors.append(f"Accepted {label.lower()} must preserve the proposed judgment")


def complete_judgment_matrix(
    query_ids: Sequence[str],
    article_ids: Sequence[str],
    judgments: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    if len(set(query_ids)) != len(query_ids):
        raise ValueError("Query ids must be unique")
    if len(set(article_ids)) != len(article_ids):
        raise ValueError("Article ids must be unique")

    known_queries = set(query_ids)
    known_articles = set(article_ids)
    existing: dict[tuple[str, str], dict[str, object]] = {}
    for judgment in judgments:
        query_id = judgment.get("query_id")
        article_id = judgment.get("article_id")
        if not isinstance(query_id, str) or query_id not in known_queries:
            raise ValueError(f"Judgment references unknown query: {query_id}")
        if not isinstance(article_id, str) or article_id not in known_articles:
            raise ValueError(f"Judgment references unknown article: {article_id}")
        pair = (query_id, article_id)
        if pair in existing:
            raise ValueError(
                f"Duplicate judgment for query {query_id} and article {article_id}"
            )
        existing[pair] = dict(judgment)

    return [
        existing.get(
            (query_id, article_id),
            {
                "query_id": query_id,
                "article_id": article_id,
                "relevance": None,
                "approaches": [],
                "review_status": "unreviewed",
            },
        )
        for query_id in sorted(query_ids)
        for article_id in sorted(article_ids)
    ]


def _records_by_id(
    records: Sequence[Mapping[str, object]],
    identifier_key: str,
    collection_name: str,
    errors: list[str],
) -> dict[str, Mapping[str, object]]:
    result: dict[str, Mapping[str, object]] = {}
    for index, record in enumerate(records):
        if not isinstance(record, Mapping):
            errors.append(f"{collection_name}[{index}] must be an object")
            continue
        identifier = record.get(identifier_key)
        if not isinstance(identifier, str) or not identifier.strip():
            errors.append(
                f"{collection_name}[{index}].{identifier_key} must be a non-empty string"
            )
            continue
        if identifier in result:
            errors.append(f"Duplicate {identifier_key}: {identifier}")
            continue
        result[identifier] = record
    return result


def validate_query_coverage(
    *,
    events: Sequence[Mapping[str, object]],
    queries: Sequence[Mapping[str, object]],
) -> dict[str, int]:
    errors: list[str] = []
    partitions_by_event: dict[str, set[str]] = {}
    for index, event in enumerate(events):
        if not isinstance(event, Mapping):
            errors.append(f"events[{index}] must be an object")
            continue
        event_id = event.get("event_id")
        partition = event.get("partition")
        if not isinstance(event_id, str) or not event_id.strip():
            continue
        if not isinstance(partition, str) or partition not in {
            "calibration",
            "evaluation",
        }:
            continue
        partitions_by_event.setdefault(event_id, set()).add(partition)

    partition_counts = {"calibration": 0, "evaluation": 0}
    queried_events: dict[str, set[str]] = {
        "calibration": set(),
        "evaluation": set(),
    }
    for index, query in enumerate(queries):
        if not isinstance(query, Mapping):
            errors.append(f"queries[{index}] must be an object")
            continue
        query_id = query.get("query_id", f"at index {index}")
        guidance = (
            query.get("expected_answer"),
            query.get("relevance_rubric"),
        )
        if not any(isinstance(value, str) and value.strip() for value in guidance):
            errors.append(
                f"Query {query_id} must have a non-empty expected_answer "
                "or relevance_rubric"
            )
        event_id = query.get("event_id")
        if not isinstance(event_id, str) or event_id not in partitions_by_event:
            errors.append(f"Query {query_id} references unknown event: {event_id}")
            continue
        partitions = partitions_by_event[event_id]
        if len(partitions) != 1:
            errors.append(
                f"Event {event_id} must belong to exactly one partition"
            )
            continue
        partition = next(iter(partitions))
        partition_counts[partition] += 1
        queried_events[partition].add(event_id)

    if len(queries) < 15:
        errors.append(f"Benchmark must contain at least 15 queries; found {len(queries)}")
    if partition_counts["calibration"] < 5:
        errors.append(
            "Benchmark must contain at least five calibration queries; "
            f"found {partition_counts['calibration']}"
        )
    if partition_counts["evaluation"] < 10:
        errors.append(
            "Benchmark must contain at least ten evaluation queries; "
            f"found {partition_counts['evaluation']}"
        )
    shared_events = queried_events["calibration"] & queried_events["evaluation"]
    if shared_events:
        errors.append(
            "Events must not be shared between calibration and evaluation: "
            + ", ".join(sorted(shared_events))
        )
    if errors:
        raise AnnotationValidationError(errors)

    return {
        "query_count": len(queries),
        "event_count": len(
            queried_events["calibration"] | queried_events["evaluation"]
        ),
        "calibration_query_count": partition_counts["calibration"],
        "evaluation_query_count": partition_counts["evaluation"],
        "calibration_event_count": len(queried_events["calibration"]),
        "evaluation_event_count": len(queried_events["evaluation"]),
    }


def validate_annotations(
    *,
    events: Sequence[Mapping[str, object]],
    queries: Sequence[Mapping[str, object]],
    approaches: Sequence[Mapping[str, object]],
    judgments: Sequence[Mapping[str, object]],
    article_ids: Sequence[str],
) -> None:
    errors: list[str] = []
    event_records = _records_by_id(events, "event_id", "events", errors)
    query_records = _records_by_id(queries, "query_id", "queries", errors)
    approach_records = _records_by_id(
        approaches, "approach_id", "approaches", errors
    )

    for event_id, event in event_records.items():
        if not isinstance(event.get("title"), str) or not event["title"].strip():
            errors.append(f"Event {event_id} must have a non-empty title")
        partition = event.get("partition")
        if not isinstance(partition, str) or partition not in {
            "calibration",
            "evaluation",
        }:
            errors.append(f"Event {event_id} has an invalid partition")

    for approach_id, approach in approach_records.items():
        if not isinstance(approach.get("label"), str) or not approach["label"].strip():
            errors.append(f"Approach {approach_id} must have a non-empty label")

    for query_id, query in query_records.items():
        if not isinstance(query.get("text"), str) or not query["text"].strip():
            errors.append(f"Query {query_id} must have non-empty text")
        event_id = query.get("event_id")
        if not isinstance(event_id, str) or event_id not in event_records:
            errors.append(f"Query {query_id} references unknown event: {event_id}")

    known_articles: set[str] = set()
    for article_id in article_ids:
        if not isinstance(article_id, str) or not article_id.strip():
            errors.append("article_ids must contain non-empty strings")
        elif article_id in known_articles:
            errors.append(f"Duplicate article id: {article_id}")
        else:
            known_articles.add(article_id)

    judged_pairs: set[tuple[str, str]] = set()
    for index, judgment in enumerate(judgments):
        if not isinstance(judgment, Mapping):
            errors.append(f"judgments[{index}] must be an object")
            continue

        query_id = judgment.get("query_id")
        article_id = judgment.get("article_id")
        if not isinstance(query_id, str) or query_id not in query_records:
            errors.append(f"Judgment references unknown query: {query_id}")
        if not isinstance(article_id, str) or article_id not in known_articles:
            errors.append(f"Judgment references unknown article: {article_id}")
        if isinstance(query_id, str) and isinstance(article_id, str):
            pair = (query_id, article_id)
            if pair in judged_pairs:
                errors.append(
                    f"Duplicate judgment for query {query_id} and article {article_id}"
                )
            judged_pairs.add(pair)

        status = judgment.get("review_status")
        if not isinstance(
            status, str
        ) or status not in {"human_reviewed", "ai_reviewed", "unreviewed"}:
            errors.append(f"judgments[{index}] has an invalid review_status")
            continue
        review_provenance = judgment.get("review_provenance")
        if status == "ai_reviewed":
            _validate_review_provenance(
                review_provenance,
                label=f"AI-reviewed judgment {index} provenance",
                errors=errors,
            )
        elif status == "unreviewed" and review_provenance is not None:
            errors.append(
                f"Unreviewed judgment {index} must not have review provenance"
            )
        elif review_provenance is not None:
            _validate_review_provenance(
                review_provenance,
                label=f"Judgment {index} provenance",
                errors=errors,
            )

        relevance = judgment.get("relevance")
        approach_ids = judgment.get("approaches")
        if not isinstance(approach_ids, list) or not all(
            isinstance(value, str) for value in approach_ids
        ):
            errors.append(f"judgments[{index}].approaches must be a list of strings")
            continue
        if len(set(approach_ids)) != len(approach_ids):
            errors.append(f"judgments[{index}].approaches contains duplicates")
        for approach_id in approach_ids:
            if approach_id not in approach_records:
                errors.append(
                    f"Judgment references unknown approach: {approach_id}"
                )

        if status == "unreviewed":
            if relevance is not None or approach_ids:
                errors.append(
                    f"Unreviewed judgment {index} must have null relevance "
                    "and no approaches"
                )
            continue

        if (
            not isinstance(relevance, int)
            or isinstance(relevance, bool)
            or relevance not in {0, 1}
        ):
            errors.append(
                f"Reviewed judgment {index} relevance must be 0 (not relevant) "
                "or 1 (relevant)"
            )
        elif relevance == 0 and approach_ids:
            errors.append(
                f"Non-relevant judgment {index} must not have approaches"
            )
        elif relevance == 1 and not approach_ids:
            errors.append(
                f"Relevant judgment {index} must have at least one approach"
            )

    if errors:
        raise AnnotationValidationError(errors)


def validate_proposals(
    *,
    provenance: Mapping[str, object],
    review_provenance: Mapping[str, object] | None = None,
    proposals: Sequence[Mapping[str, object]],
    queries: Sequence[Mapping[str, object]],
    approaches: Sequence[Mapping[str, object]],
    article_ids: Sequence[str],
) -> None:
    errors: list[str] = []
    for field in (
        "assistant",
        "model_version",
        "prompt_version",
        "prompt_sha256",
        "snapshot_id",
    ):
        value = provenance.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"Proposal provenance {field} must be a non-empty string")

    query_records = _records_by_id(queries, "query_id", "queries", errors)
    approach_records = _records_by_id(
        approaches, "approach_id", "approaches", errors
    )
    has_ai_review = any(
        isinstance(proposal, Mapping) and proposal.get("ai_review") is not None
        for proposal in proposals
    )
    if review_provenance is not None:
        _validate_review_provenance(
            review_provenance,
            label="Review provenance",
            errors=errors,
        )
    elif has_ai_review:
        errors.append("AI reviews require review provenance")
    known_articles = set(article_ids)
    if len(known_articles) != len(article_ids):
        errors.append("article_ids must be unique")

    proposal_pairs: set[tuple[str, str]] = set()
    for index, proposal in enumerate(proposals):
        if not isinstance(proposal, Mapping):
            errors.append(f"proposals[{index}] must be an object")
            continue

        query_id = proposal.get("query_id")
        article_id = proposal.get("article_id")
        if not isinstance(query_id, str) or query_id not in query_records:
            errors.append(f"Proposal references unknown query: {query_id}")
        if not isinstance(article_id, str) or article_id not in known_articles:
            errors.append(f"Proposal references unknown article: {article_id}")
        if isinstance(query_id, str) and isinstance(article_id, str):
            pair = (query_id, article_id)
            if pair in proposal_pairs:
                errors.append(
                    f"Duplicate proposal for query {query_id} and article {article_id}"
                )
            proposal_pairs.add(pair)

        relevance = proposal.get("proposed_relevance")
        if (
            not isinstance(relevance, int)
            or isinstance(relevance, bool)
            or relevance not in {0, 1}
        ):
            errors.append(f"Proposal {index} relevance must be 0 or 1")

        proposal_approaches = proposal.get("proposed_approaches")
        if not isinstance(proposal_approaches, list) or not all(
            isinstance(value, str) for value in proposal_approaches
        ):
            errors.append(f"Proposal {index} approaches must be a list of strings")
            proposal_approaches = []
        if len(set(proposal_approaches)) != len(proposal_approaches):
            errors.append(f"Proposal {index} approaches contains duplicates")
        for approach_id in proposal_approaches:
            if approach_id not in approach_records:
                errors.append(f"Proposal references unknown approach: {approach_id}")

        if relevance == 0 and proposal_approaches:
            errors.append(f"Non-relevant proposal {index} must not have approaches")
        elif relevance == 1 and not proposal_approaches:
            errors.append(
                f"Relevant proposal {index} must have at least one approach"
            )

        evidence = proposal.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"Proposal {index} must include evidence")
        else:
            for evidence_index, item in enumerate(evidence):
                if not isinstance(item, Mapping):
                    errors.append(
                        f"Proposal {index} evidence[{evidence_index}] must be an object"
                    )
                    continue
                for field in ("source_path", "excerpt", "rationale"):
                    value = item.get(field)
                    if not isinstance(value, str) or not value.strip():
                        errors.append(
                            f"Proposal {index} evidence[{evidence_index}].{field} "
                            "must be a non-empty string"
                        )

        for review_field, review_label in (
            ("human_review", "Human review"),
            ("ai_review", "AI review"),
        ):
            review = proposal.get(review_field)
            if review is None:
                continue
            if not isinstance(review, Mapping):
                errors.append(
                    f"Proposal {index} {review_field} must be an object or null"
                )
                continue
            _validate_review_record(
                review,
                label=review_label,
                proposal=proposal,
                approach_records=approach_records,
                errors=errors,
            )
            if review_field == "ai_review":
                rationale = review.get("rationale")
                if not isinstance(rationale, str) or not rationale.strip():
                    errors.append(f"AI review {index} rationale must be non-empty")
                evidence = review.get("evidence")
                if not isinstance(evidence, list) or not evidence:
                    errors.append(f"AI review {index} must include evidence")
                    continue
                for evidence_index, item in enumerate(evidence):
                    if not isinstance(item, Mapping):
                        errors.append(
                            f"AI review {index} evidence[{evidence_index}] "
                            "must be an object"
                        )
                        continue
                    for field in ("source_path", "excerpt"):
                        value = item.get(field)
                        if not isinstance(value, str) or not value.strip():
                            errors.append(
                                f"AI review {index} evidence[{evidence_index}]."
                                f"{field} must be a non-empty string"
                            )

    if errors:
        raise AnnotationValidationError(errors)


def reviewed_judgments_from_proposals(
    proposals: Sequence[Mapping[str, object]],
    *,
    review_provenance: Mapping[str, object] | None = None,
) -> list[dict[str, object]]:
    reviewed: list[dict[str, object]] = []
    for index, proposal in enumerate(proposals):
        human_review = proposal.get("human_review")
        ai_review = proposal.get("ai_review")
        if isinstance(human_review, Mapping):
            review = human_review
            review_status = "human_reviewed"
        elif isinstance(ai_review, Mapping):
            review = ai_review
            review_status = "ai_reviewed"
            provenance_errors: list[str] = []
            if not _validate_review_provenance(
                review_provenance,
                label="Review provenance",
                errors=provenance_errors,
            ):
                raise ValueError(
                    f"Invalid AI review provenance for proposal {index}: "
                    + "; ".join(provenance_errors)
                )
        else:
            continue
        decision = review.get("decision")
        relevance = review.get("relevance")
        approaches = review.get("approaches")
        reviewer = review.get("reviewer")
        if (
            not isinstance(decision, str)
            or decision not in {"accept", "correct"}
            or not isinstance(reviewer, str)
            or not reviewer.strip()
            or not isinstance(relevance, int)
            or isinstance(relevance, bool)
            or relevance not in {0, 1}
            or not isinstance(approaches, list)
            or not all(isinstance(value, str) for value in approaches)
            or (relevance == 0 and approaches)
            or (relevance == 1 and not approaches)
            or (
                decision == "accept"
                and (
                    relevance != proposal.get("proposed_relevance")
                    or approaches != proposal.get("proposed_approaches")
                )
            )
        ):
            raise ValueError(f"Invalid {review_status} record for proposal {index}")
        judgment: dict[str, object] = {
            "query_id": proposal["query_id"],
            "article_id": proposal["article_id"],
            "relevance": relevance,
            "approaches": approaches,
            "review_status": review_status,
        }
        if review_status == "ai_reviewed":
            if review_provenance is None:
                raise ValueError(
                    f"AI-reviewed proposal {index} is missing review provenance"
                )
            judgment["review_provenance"] = {
                field: review_provenance[field]
                for field in REVIEW_PROVENANCE_FIELDS
            }
        reviewed.append(judgment)
    return reviewed
