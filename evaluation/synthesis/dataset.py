"""Load and validate synthesis cases separately from answer references."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path

from evaluation.synthesis.contracts import (
    Case,
    Dataset,
    Event,
    EvidenceCondition,
    ExpectedFact,
    Partition,
    Passage,
    Reference,
    Review,
    ReviewStatus,
    Track,
    canonical_hash,
    validate_dataset,
)
from evaluation.synthesis.corpus import _object, _string, load_corpus

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET_DIR = PROJECT_ROOT / "evaluation/dataset/synthesis"


def _items(value: object, field: str) -> list[object]:
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list")
    return value


def _integer(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be an integer")
    return value


def _optional_string(value: object, field: str) -> str | None:
    return None if value is None else _string(value, field)


def _identifiers(value: object, field: str) -> tuple[str, ...]:
    return tuple(_string(item, field) for item in _items(value, field))


def _passage(value: object) -> Passage:
    record = _object(value, "passage")
    return Passage(
        passage_id=_string(record.get("passage_id"), "passage_id"),
        article_id=_string(record.get("article_id"), "article_id"),
        source_path=_string(record.get("source_path"), "source_path"),
        source=_string(record.get("source"), "source"),
        article_sha256=_string(record.get("article_sha256"), "article_sha256"),
        text=_string(record.get("text"), "text"),
        text_sha256=_string(record.get("text_sha256"), "text_sha256"),
        start=_integer(record.get("start"), "start"),
        end=_integer(record.get("end"), "end"),
        editorial_date=_optional_string(record.get("editorial_date"), "editorial_date"),
        date_provenance=_optional_string(record.get("date_provenance"), "date_provenance"),
    )


def _case(value: object) -> Case:
    record = _object(value, "case")
    return Case(
        case_id=_string(record.get("case_id"), "case_id"),
        event_id=_string(record.get("event_id"), "event_id"),
        partition=Partition(_string(record.get("partition"), "partition")),
        question=_string(record.get("question"), "question"),
        track=Track(_string(record.get("track"), "track")),
        condition=EvidenceCondition(_string(record.get("condition"), "condition")),
        passage_ids=_identifiers(record.get("passage_ids"), "passage_ids"),
    )


def _fact(value: object) -> ExpectedFact:
    record = _object(value, "expected fact")
    answerable = record.get("answerable")
    if not isinstance(answerable, bool):
        raise ValueError("answerable must be boolean")
    return ExpectedFact(
        fact_id=_string(record.get("fact_id"), "fact_id"),
        text=_string(record.get("text"), "fact text"),
        supporting_passage_ids=_identifiers(
            record.get("supporting_passage_ids"), "supporting_passage_ids"
        ),
        answerable=answerable,
    )


def _reference(value: object) -> Reference:
    record = _object(value, "reference")
    review = _object(record.get("review"), "review")
    return Reference(
        case_id=_string(record.get("case_id"), "case_id"),
        facts=tuple(_fact(item) for item in _items(record.get("facts"), "facts")),
        expected_behavior=_string(record.get("expected_behavior"), "expected_behavior"),
        review=Review(
            status=ReviewStatus(_string(review.get("status"), "review status")),
            reviewer=_optional_string(review.get("reviewer"), "reviewer"),
            model_version=_optional_string(review.get("model_version"), "model_version"),
            instruction_sha256=_optional_string(
                review.get("instruction_sha256"), "instruction_sha256"
            ),
        ),
        rubric_version=_string(record.get("rubric_version"), "rubric_version"),
    )


def atomic_write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.",
            suffix=".tmp", delete=False,
        ) as output:
            temporary_path = Path(output.name)
            json.dump(value, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def save_dataset(directory: Path, dataset: Dataset, *, overwrite: bool = False) -> None:
    validate_dataset(dataset)
    if not overwrite and (
        (directory / "cases.json").exists() or (directory / "references.json").exists()
    ):
        raise FileExistsError("Synthesis dataset already exists; choose a new output directory")
    record = asdict(dataset)
    references = record.pop("references")
    digest = canonical_hash(record)
    atomic_write_json(directory / "cases.json", record)
    atomic_write_json(
        directory / "references.json",
        {
            "schema_version": dataset.schema_version,
            "snapshot_id": dataset.snapshot_id,
            "cases_sha256": digest,
            "references": references,
        },
    )


def load_dataset(directory: Path) -> Dataset:
    cases = _object(json.loads((directory / "cases.json").read_text(encoding="utf-8")), "cases file")
    references = _object(
        json.loads((directory / "references.json").read_text(encoding="utf-8")), "references file"
    )
    if references.get("cases_sha256") != canonical_hash(cases):
        raise ValueError("References do not match the cases file hash")
    if references.get("snapshot_id") != cases.get("snapshot_id"):
        raise ValueError("References and cases identify different snapshots")
    version = _integer(cases.get("schema_version"), "schema_version")
    if _integer(references.get("schema_version"), "reference schema_version") != version:
        raise ValueError("References and cases use different schema versions")
    events = []
    for item in _items(cases.get("events"), "events"):
        event = _object(item, "event")
        events.append(
            Event(
                _string(event.get("event_id"), "event_id"),
                Partition(_string(event.get("partition"), "partition")),
            )
        )
    result = Dataset(
        snapshot_id=_string(cases.get("snapshot_id"), "snapshot_id"),
        events=tuple(events),
        passages=tuple(_passage(item) for item in _items(cases.get("passages"), "passages")),
        cases=tuple(_case(item) for item in _items(cases.get("cases"), "cases")),
        references=tuple(
            _reference(item) for item in _items(references.get("references"), "references")
        ),
        schema_version=version,
    )
    validate_dataset(result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    parser.add_argument(
        "--snapshot", type=Path, default=PROJECT_ROOT / "evaluation/dataset/corpus-snapshot.json"
    )
    parser.add_argument("--data-dir", type=Path, default=PROJECT_ROOT / "data")
    parser.add_argument("--require-complete", action="store_true")
    parser.add_argument("--summary-output", type=Path)
    args = parser.parse_args()
    dataset = load_dataset(args.dataset_dir)
    corpus = load_corpus(args.snapshot, args.data_dir)
    corpus.validate_dataset_sources(dataset)
    summary = validate_dataset(dataset, require_complete=args.require_complete)
    report = {
        **asdict(summary),
        "dataset_sha256": canonical_hash(asdict(dataset)),
        "controlled_coverage": {
            partition.value: {
                condition.value: sum(
                    case.partition == partition
                    and case.condition == condition
                    and case.track == Track.CONTROLLED
                    for case in dataset.cases
                )
                for condition in EvidenceCondition
            }
            for partition in Partition
        },
    }
    if args.summary_output is not None:
        atomic_write_json(args.summary_output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
