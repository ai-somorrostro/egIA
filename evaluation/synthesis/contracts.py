"""Validated contracts shared by synthesis preparation and evaluation."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Iterable, TypeVar


class Partition(StrEnum):
    CALIBRATION = "calibration"
    EVALUATION = "evaluation"


class Track(StrEnum):
    CONTROLLED = "controlled"
    INTEGRATION = "integration"


class EvidenceCondition(StrEnum):
    SUFFICIENT = "sufficient"
    PARTIAL = "partial"
    IRRELEVANT = "irrelevant"
    ABSENT = "absent"
    CONFLICTING = "conflicting"
    MULTISOURCE = "multisource"


class ReviewStatus(StrEnum):
    HUMAN = "human_reviewed"
    AI = "ai_reviewed"
    PENDING = "unreviewed"


class ExecutionStatus(StrEnum):
    PENDING = "pending"
    COMPLETE = "complete"
    FAILED = "failed"
    BLOCKED = "blocked"
    TRUNCATED = "truncated"


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_hash(value: object) -> str:
    return text_hash(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    )


def _text(value: object, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")


def _digest(value: object, field: str) -> None:
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError(f"{field} must be a SHA-256 digest")


def relative_source_path(value: str) -> PurePosixPath:
    _text(value, "source_path")
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or ".." in path.parts
        or path.as_posix() != value
        or path.suffix.lower() != ".md"
        or "\\" in value
    ):
        raise ValueError("source_path must be a relative Markdown corpus path")
    return path


def _positive_integer(value: int, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{field} must be a positive integer")


def _enum(value: StrEnum, enum_type: type[StrEnum], field: str) -> None:
    if not isinstance(value, enum_type):
        raise ValueError(f"{field} must be a {enum_type.__name__}")


T = TypeVar("T")


def _indexed(values: Iterable[tuple[str, T]], field: str) -> dict[str, T]:
    result: dict[str, T] = {}
    for identifier, value in values:
        _text(identifier, field)
        if identifier in result:
            raise ValueError(f"Duplicate {field}: {identifier}")
        result[identifier] = value
    return result


@dataclass(frozen=True)
class Event:
    event_id: str
    partition: Partition

    def __post_init__(self) -> None:
        _text(self.event_id, "event_id")
        _enum(self.partition, Partition, "partition")


@dataclass(frozen=True)
class Passage:
    passage_id: str
    article_id: str
    source_path: str
    source: str
    article_sha256: str
    text: str
    text_sha256: str
    start: int
    end: int
    editorial_date: str | None = None
    date_provenance: str | None = None

    def __post_init__(self) -> None:
        _text(self.passage_id, "passage_id")
        _digest(self.article_sha256, "article_sha256")
        if self.article_id != f"sha256:{self.article_sha256}":
            raise ValueError("article_id must match article_sha256")
        relative_source_path(self.source_path)
        _text(self.source, "source")
        _text(self.text, "passage text")
        _digest(self.text_sha256, "text_sha256")
        if text_hash(self.text) != self.text_sha256:
            raise ValueError("Passage text hash does not match")
        if (
            isinstance(self.start, bool)
            or not isinstance(self.start, int)
            or self.start < 0
            or isinstance(self.end, bool)
            or not isinstance(self.end, int)
            or self.end - self.start != len(self.text)
        ):
            raise ValueError("Passage offsets must span its exact cleaned text")
        if (self.editorial_date is None) != (self.date_provenance is None):
            raise ValueError("Editorial date and provenance must be supplied together")
        if self.editorial_date is not None:
            _text(self.editorial_date, "editorial_date")
            _text(self.date_provenance, "date_provenance")


@dataclass(frozen=True)
class Review:
    status: ReviewStatus
    reviewer: str | None = None
    model_version: str | None = None
    instruction_sha256: str | None = None

    def __post_init__(self) -> None:
        _enum(self.status, ReviewStatus, "review status")
        if self.status == ReviewStatus.PENDING:
            if any(
                item is not None
                for item in (self.reviewer, self.model_version, self.instruction_sha256)
            ):
                raise ValueError("Unreviewed references cannot claim review provenance")
            return
        _text(self.reviewer, "reviewer")
        if self.status == ReviewStatus.AI:
            _text(self.model_version, "model_version")
            _digest(self.instruction_sha256, "instruction_sha256")
        elif self.model_version is not None or self.instruction_sha256 is not None:
            raise ValueError("Human review must not use automatic-review provenance")


@dataclass(frozen=True)
class ExpectedFact:
    fact_id: str
    text: str
    supporting_passage_ids: tuple[str, ...]
    answerable: bool

    def __post_init__(self) -> None:
        _text(self.fact_id, "fact_id")
        _text(self.text, "fact text")
        if not isinstance(self.answerable, bool):
            raise ValueError("answerable must be boolean")
        if not self.supporting_passage_ids:
            raise ValueError("Expected facts require source support even when not answerable")
        _indexed(((item, item) for item in self.supporting_passage_ids), "fact passage_id")


@dataclass(frozen=True)
class Reference:
    case_id: str
    facts: tuple[ExpectedFact, ...]
    expected_behavior: str
    review: Review
    rubric_version: str

    def __post_init__(self) -> None:
        _text(self.case_id, "reference case_id")
        _text(self.expected_behavior, "expected_behavior")
        _text(self.rubric_version, "rubric_version")
        _indexed(((fact.fact_id, fact) for fact in self.facts), "fact_id")


@dataclass(frozen=True)
class Case:
    case_id: str
    event_id: str
    partition: Partition
    question: str
    track: Track
    condition: EvidenceCondition
    passage_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        for field in ("case_id", "event_id", "question"):
            _text(getattr(self, field), field)
        _enum(self.partition, Partition, "case partition")
        _enum(self.track, Track, "track")
        _enum(self.condition, EvidenceCondition, "condition")
        _indexed(((item, item) for item in self.passage_ids), "case passage_id")
        if self.condition == EvidenceCondition.ABSENT:
            if self.passage_ids:
                raise ValueError("Absent evidence requires an empty context")
        elif not self.passage_ids:
            raise ValueError("Only absent evidence may have an empty context")


@dataclass(frozen=True)
class Dataset:
    snapshot_id: str
    events: tuple[Event, ...]
    passages: tuple[Passage, ...]
    cases: tuple[Case, ...]
    references: tuple[Reference, ...]
    schema_version: int = 1


@dataclass(frozen=True)
class DatasetSummary:
    mode: str
    case_count: int
    event_count: int
    review_counts: dict[str, int]
    missing_conditions: dict[str, list[str]]
    tracks: tuple[str, ...]


@dataclass(frozen=True)
class Protocol:
    dataset_sha256: str
    model_manifest_sha256: str
    generation_prompt_sha256: str
    judge_prompt_sha256: str
    calibration_sha256: str
    case_ids: tuple[str, ...]
    max_output_tokens: int
    seed: int
    bootstrap_samples: int
    confidence_level: float
    selection_policy: str = "strict_support"

    def __post_init__(self) -> None:
        for field in (
            "dataset_sha256",
            "model_manifest_sha256",
            "generation_prompt_sha256",
            "judge_prompt_sha256",
            "calibration_sha256",
        ):
            _digest(getattr(self, field), field)
        if not self.case_ids:
            raise ValueError("A frozen protocol requires cases")
        _indexed(((item, item) for item in self.case_ids), "protocol case_id")
        _positive_integer(self.max_output_tokens, "max_output_tokens")
        _positive_integer(self.bootstrap_samples, "bootstrap_samples")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValueError("seed must be an integer")
        if (
            isinstance(self.confidence_level, bool)
            or not isinstance(self.confidence_level, (float, int))
            or not math.isfinite(self.confidence_level)
            or not 0 < self.confidence_level < 1
        ):
            raise ValueError("confidence_level must be finite and between zero and one")
        if self.selection_policy != "strict_support":
            raise ValueError("Only the confirmed strict_support policy is supported")

    def validate_dataset(self, dataset: Dataset) -> None:
        validate_dataset(dataset, require_complete=True)
        if canonical_hash(asdict(dataset)) != self.dataset_sha256:
            raise ValueError("Frozen protocol dataset hash does not match")
        if set(self.case_ids) != {case.case_id for case in dataset.cases}:
            raise ValueError("Frozen protocol must include every dataset case exactly once")


def validate_dataset(dataset: Dataset, *, require_complete: bool = False) -> DatasetSummary:
    if (
        isinstance(dataset.schema_version, bool)
        or not isinstance(dataset.schema_version, int)
        or dataset.schema_version != 1
    ):
        raise ValueError("Unsupported synthesis dataset schema_version")
    if not isinstance(dataset.snapshot_id, str) or not dataset.snapshot_id.startswith("sha256:"):
        raise ValueError("snapshot_id must identify the corpus")
    _digest(dataset.snapshot_id.removeprefix("sha256:"), "snapshot_id")
    events = _indexed(((event.event_id, event) for event in dataset.events), "event_id")
    passages = _indexed(((passage.passage_id, passage) for passage in dataset.passages), "passage_id")
    cases = _indexed(((case.case_id, case) for case in dataset.cases), "case_id")
    references = _indexed(((ref.case_id, ref) for ref in dataset.references), "reference case_id")
    if not cases:
        raise ValueError("A synthesis dataset requires cases")
    if cases.keys() != references.keys():
        raise ValueError("Each case requires exactly one reference, with no orphan references")
    used_events: set[str] = set()
    coverage: dict[str, set[str]] = {partition.value: set() for partition in Partition}
    for case in cases.values():
        if case.event_id not in events:
            raise ValueError(f"Unknown event_id: {case.event_id}")
        if events[case.event_id].partition != case.partition:
            raise ValueError(f"Event crosses partitions: {case.event_id}")
        used_events.add(case.event_id)
        if set(case.passage_ids) - passages.keys():
            raise ValueError(f"Unknown context passage in {case.case_id}")
        if case.track == Track.CONTROLLED:
            coverage[case.partition.value].add(case.condition.value)
        reference = references[case.case_id]
        for fact in reference.facts:
            if set(fact.supporting_passage_ids) - passages.keys():
                raise ValueError(f"Unknown reference support in {case.case_id}/{fact.fact_id}")
            if fact.answerable and not set(fact.supporting_passage_ids).issubset(case.passage_ids):
                raise ValueError(f"Answerable fact has support outside context: {fact.fact_id}")
        answerable = [fact for fact in reference.facts if fact.answerable]
        if case.condition in (EvidenceCondition.ABSENT, EvidenceCondition.IRRELEVANT) and answerable:
            raise ValueError(f"{case.condition} evidence cannot have answerable facts")
        if case.condition in (
            EvidenceCondition.SUFFICIENT,
            EvidenceCondition.MULTISOURCE,
        ) and (not reference.facts or len(answerable) != len(reference.facts)):
            raise ValueError(f"{case.condition} evidence requires all requested facts to be answerable")
        if case.condition == EvidenceCondition.PARTIAL and (
            not answerable or len(answerable) == len(reference.facts)
        ):
            raise ValueError("Partial evidence requires answerable and unavailable facts")
        if case.condition == EvidenceCondition.MULTISOURCE and len(
            {passages[identifier].source for identifier in case.passage_ids}
        ) < 2:
            raise ValueError("Multisource evidence requires distinct sources")
    if used_events != events.keys():
        raise ValueError("Dataset contains events without cases")
    missing = {
        partition: sorted({condition.value for condition in EvidenceCondition} - conditions)
        for partition, conditions in coverage.items()
    }
    reviews = Counter(reference.review.status.value for reference in references.values())
    tracks = tuple(sorted({case.track.value for case in cases.values()}))
    complete = not any(missing.values()) and not reviews[ReviewStatus.PENDING.value]
    complete = complete and set(tracks) == {track.value for track in Track}
    if require_complete and not complete:
        raise ValueError("Dataset is pilot-only: coverage, tracks or reviewed references are incomplete")
    return DatasetSummary(
        mode="complete" if complete else "pilot",
        case_count=len(cases),
        event_count=len(events),
        review_counts={status.value: reviews[status.value] for status in ReviewStatus},
        missing_conditions=missing,
        tracks=tracks,
    )


def candidate_payload(case: Case, passages: Iterable[Passage]) -> dict[str, object]:
    by_id = _indexed(((passage.passage_id, passage) for passage in passages), "passage_id")
    unknown = set(case.passage_ids) - by_id.keys()
    if unknown:
        raise ValueError(f"Unknown candidate context passages: {sorted(unknown)}")
    return {
        "question": case.question,
        "passages": [
            {
                "id": identifier,
                "text": by_id[identifier].text,
                "source": by_id[identifier].source,
                "editorial_date": by_id[identifier].editorial_date,
            }
            for identifier in case.passage_ids
        ],
    }
