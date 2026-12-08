"""Materialize draft source selectors without generating candidate answers."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from evaluation.synthesis.contracts import (
    Case,
    Dataset,
    Event,
    EvidenceCondition,
    ExpectedFact,
    Partition,
    Reference,
    Review,
    ReviewStatus,
    Track,
    validate_dataset,
)
from evaluation.synthesis.corpus import _object, _string, load_corpus
from evaluation.synthesis.dataset import (
    DEFAULT_DATASET_DIR,
    PROJECT_ROOT,
    _identifiers,
    _items,
    save_dataset,
)


def _paragraph_offsets(text: str, anchor: str) -> tuple[int, int]:
    matches = [paragraph for paragraph in text.split("\n\n") if anchor in paragraph]
    if len(matches) != 1 or text.count(matches[0]) != 1:
        raise ValueError(f"Seed selector requires one source paragraph: {anchor!r}")
    start = text.index(matches[0])
    return start, start + len(matches[0])


def prepare_controlled(seeds_path: Path, snapshot_path: Path, data_dir: Path) -> Dataset:
    seeds = _object(json.loads(seeds_path.read_text(encoding="utf-8")), "seeds")
    corpus = load_corpus(snapshot_path, data_dir)
    by_path = {
        path: article for article in corpus.articles.values() for path in article.source_paths
    }
    review = Review(ReviewStatus.PENDING)
    passages = []
    for item in _items(seeds.get("passages"), "seed passages"):
        selector = _object(item, "passage selector")
        path = _string(selector.get("source_path"), "source_path")
        article = by_path.get(path)
        if article is None:
            raise ValueError(f"Seed source is not in the snapshot: {path}")
        anchor = _string(selector.get("paragraph_contains"), "paragraph_contains")
        start, end = _paragraph_offsets(article.text, anchor)
        through = selector.get("through_paragraph_contains")
        if through is not None:
            last_start, end = _paragraph_offsets(
                article.text, _string(through, "through_paragraph_contains")
            )
            if last_start < start:
                raise ValueError(f"Seed paragraph range is reversed: {path}")
        passages.append(
            article.passage(
                _string(selector.get("passage_id"), "passage_id"),
                start=start,
                end=end,
                source_path=path,
            )
        )
    source_events = {
        _string(record.get("event_id"), "event_id"): Partition(
            _string(record.get("partition"), "partition")
        )
        for value in _items(
            json.loads((PROJECT_ROOT / "evaluation/dataset/events.json").read_text(encoding="utf-8")),
            "historical events",
        )
        for record in (_object(value, "historical event"),)
    }
    source_queries = {
        _string(record.get("query_id"), "query_id"): record
        for value in _items(
            json.loads((PROJECT_ROOT / "evaluation/dataset/queries.json").read_text(encoding="utf-8")),
            "historical queries",
        )
        for record in (_object(value, "historical query"),)
    }
    events: dict[str, Event] = {}
    cases = []
    references = []
    for item in _items(seeds.get("cases"), "seed cases"):
        record = _object(item, "seed case")
        query_id = record.get("query_id")
        if query_id is not None:
            query = source_queries.get(_string(query_id, "query_id"))
            if query is None:
                raise ValueError(f"Unknown historical query: {query_id}")
            event_id = _string(query.get("event_id"), "query event_id")
            if event_id not in source_events:
                raise ValueError(f"Unknown historical event: {event_id}")
            partition = source_events[event_id]
            question = _string(query.get("text"), "query text")
        else:
            event_id = _string(record.get("event_id"), "seed event_id")
            partition = Partition(_string(record.get("partition"), "seed partition"))
            if event_id in source_events and source_events[event_id] != partition:
                raise ValueError(f"Seed changes a historical event partition: {event_id}")
            question = _string(record.get("question"), "seed question")
        if event_id in events and events[event_id].partition != partition:
            raise ValueError(f"Seed event crosses partitions: {event_id}")
        events[event_id] = Event(event_id, partition)
        case = Case(
            case_id=_string(record.get("case_id"), "case_id"),
            event_id=event_id,
            partition=partition,
            question=question,
            track=Track.CONTROLLED,
            condition=EvidenceCondition(_string(record.get("condition"), "condition")),
            passage_ids=_identifiers(record.get("passage_ids"), "case passage_ids"),
        )
        facts = []
        for index, value in enumerate(_items(record.get("facts"), "seed facts"), start=1):
            fact = _object(value, "seed fact")
            answerable = fact.get("answerable")
            if not isinstance(answerable, bool):
                raise ValueError("Seed answerable must be boolean")
            facts.append(
                ExpectedFact(
                    fact_id=f"F{index}",
                    text=_string(fact.get("text"), "fact text"),
                    supporting_passage_ids=_identifiers(fact.get("support"), "fact support"),
                    answerable=answerable,
                )
            )
        cases.append(case)
        references.append(
            Reference(
                case_id=case.case_id,
                facts=tuple(facts),
                expected_behavior=_string(record.get("expected_behavior"), "expected_behavior"),
                review=review,
                rubric_version="source-grounded-synthesis-v1",
            )
        )
    dataset = Dataset(
        snapshot_id=corpus.snapshot_id,
        events=tuple(sorted(events.values(), key=lambda event: event.event_id)),
        passages=tuple(passages),
        cases=tuple(cases),
        references=tuple(references),
    )
    validate_dataset(dataset)
    corpus.validate_dataset_sources(dataset)
    return dataset


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=Path, default=DEFAULT_DATASET_DIR / "seeds.json")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Replace generated files, resetting all reference reviews to pending",
    )
    parser.add_argument(
        "--snapshot", type=Path, default=PROJECT_ROOT / "evaluation/dataset/corpus-snapshot.json"
    )
    parser.add_argument("--data-dir", type=Path, default=PROJECT_ROOT / "data")
    args = parser.parse_args()
    dataset = prepare_controlled(args.seeds, args.snapshot, args.data_dir)
    save_dataset(args.output_dir, dataset, overwrite=args.replace)
    print(json.dumps(asdict(validate_dataset(dataset)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
