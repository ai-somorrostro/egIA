from __future__ import annotations

import io
import json
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from evaluation.dataset.snapshot import build_manifest, write_manifest
from evaluation.judge.client import LocalJudgeClient
from evaluation.synthesis.corpus import load_corpus
from evaluation.synthesis.dataset import atomic_write_json, load_dataset, save_dataset
from evaluation.synthesis.prepare import _paragraph_offsets
from evaluation.synthesis.review_references import review_references, validate_review
from evaluation.synthesis.contracts import (
    Case,
    Dataset,
    EvidenceCondition,
    Event,
    ExpectedFact,
    Partition,
    Passage,
    Protocol,
    Reference,
    Review,
    ReviewStatus,
    Track,
    candidate_payload,
    canonical_hash,
    text_hash,
    validate_dataset,
)


def sample_dataset() -> Dataset:
    text = "El puente se reabrió el martes."
    article_hash = text_hash(text)
    passage = Passage(
        passage_id="P1",
        article_id=f"sha256:{article_hash}",
        source_path="medio/noticia.md",
        source="medio",
        article_sha256=article_hash,
        text=text,
        text_sha256=text_hash(text),
        start=0,
        end=len(text),
    )
    case = Case(
        case_id="reapertura",
        event_id="puente",
        partition=Partition.CALIBRATION,
        question="¿Cuándo se reabrió el puente?",
        track=Track.CONTROLLED,
        condition=EvidenceCondition.SUFFICIENT,
        passage_ids=("P1",),
    )
    reference = Reference(
        case_id=case.case_id,
        facts=(ExpectedFact("fecha", "El martes.", ("P1",), True),),
        expected_behavior="Responder con la fecha y citar P1.",
        review=Review(ReviewStatus.PENDING),
        rubric_version="test-v1",
    )
    return Dataset(
        snapshot_id=f"sha256:{text_hash('snapshot')}",
        events=(Event("puente", Partition.CALIBRATION),),
        passages=(passage,),
        cases=(case,),
        references=(reference,),
    )


def complete_dataset() -> Dataset:
    dataset = sample_dataset()
    extra = replace(
        dataset.passages[0], passage_id="P2", source="otro", source_path="otro/noticia.md"
    )
    events = tuple(Event(partition.value, partition) for partition in Partition)
    cases = []
    references = []
    for event in events:
        for condition in EvidenceCondition:
            case = replace(
                dataset.cases[0],
                case_id=f"{event.event_id}-{condition}",
                event_id=event.event_id,
                partition=event.partition,
                condition=condition,
                passage_ids=() if condition == EvidenceCondition.ABSENT else ("P1", "P2"),
            )
            fact = replace(
                dataset.references[0].facts[0],
                answerable=condition not in (EvidenceCondition.ABSENT, EvidenceCondition.IRRELEVANT),
            )
            facts = (fact,)
            if condition == EvidenceCondition.PARTIAL:
                facts += (replace(fact, fact_id="otro-hecho", answerable=False),)
            reference = replace(
                dataset.references[0],
                case_id=case.case_id,
                facts=facts,
                review=Review(
                    ReviewStatus.AI, "test reviewer", "test-model", text_hash("instruction")
                ),
            )
            cases.extend((case, replace(case, case_id=f"{case.case_id}-real", track=Track.INTEGRATION)))
            references.extend((reference, replace(reference, case_id=f"{case.case_id}-real")))
    return replace(
        dataset,
        events=events,
        passages=(*dataset.passages, extra),
        cases=tuple(cases),
        references=tuple(references),
    )


class DatasetContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dataset = sample_dataset()

    def test_rejects_duplicate_identifiers_and_missing_references(self) -> None:
        for field, value in (
            ("cases", self.dataset.cases * 2),
            ("events", self.dataset.events * 2),
            ("passages", self.dataset.passages * 2),
            ("references", self.dataset.references * 2),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Duplicate"):
                validate_dataset(replace(self.dataset, **{field: value}))
        with self.assertRaisesRegex(ValueError, "exactly one reference"):
            validate_dataset(replace(self.dataset, references=()))

    def test_rejects_event_leakage_across_tracks_and_partitions(self) -> None:
        leaked = replace(
            self.dataset.cases[0],
            case_id="integration",
            partition=Partition.EVALUATION,
            track=Track.INTEGRATION,
        )
        reference = replace(self.dataset.references[0], case_id=leaked.case_id)
        with self.assertRaisesRegex(ValueError, "crosses partitions"):
            validate_dataset(
                replace(
                    self.dataset,
                    cases=(*self.dataset.cases, leaked),
                    references=(*self.dataset.references, reference),
                )
            )

    def test_unknown_support_and_answerable_facts_outside_context_are_invalid(self) -> None:
        reference = self.dataset.references[0]
        for fact, message in (
            (replace(reference.facts[0], supporting_passage_ids=("missing",)), "Unknown reference"),
            (reference.facts[0], "outside context"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                case = self.dataset.cases[0]
                if message == "outside context":
                    case = replace(case, condition=EvidenceCondition.ABSENT, passage_ids=())
                validate_dataset(
                    replace(
                        self.dataset,
                        cases=(case,),
                        references=(replace(reference, facts=(fact,)),),
                    )
                )

    def test_absence_partial_and_multisource_conditions_are_checked(self) -> None:
        with self.assertRaisesRegex(ValueError, "empty context"):
            replace(self.dataset.cases[0], condition=EvidenceCondition.ABSENT)
        for condition, message in (
            (EvidenceCondition.PARTIAL, "Partial"),
            (EvidenceCondition.MULTISOURCE, "distinct sources"),
        ):
            with self.subTest(condition=condition), self.assertRaisesRegex(ValueError, message):
                validate_dataset(
                    replace(
                        self.dataset,
                        cases=(replace(self.dataset.cases[0], condition=condition),),
                    )
                )

    def test_incomplete_coverage_or_pending_review_only_allows_pilot(self) -> None:
        summary = validate_dataset(self.dataset)
        self.assertEqual(summary.mode, "pilot")
        self.assertEqual(
            summary.review_counts,
            {"human_reviewed": 0, "ai_reviewed": 0, "unreviewed": 1},
        )
        self.assertIn("conflicting", summary.missing_conditions["evaluation"])
        with self.assertRaisesRegex(ValueError, "pilot-only"):
            validate_dataset(self.dataset, require_complete=True)

    def test_automatic_provenance_cannot_be_presented_as_human_review(self) -> None:
        with self.assertRaisesRegex(ValueError, "model_version"):
            Review(ReviewStatus.AI, reviewer="local judge")
        with self.assertRaisesRegex(ValueError, "Human review"):
            Review(ReviewStatus.HUMAN, reviewer="reviewer", model_version="a-model")

    def test_candidate_payload_excludes_references_and_preserves_passage_order(self) -> None:
        payload = candidate_payload(self.dataset.cases[0], self.dataset.passages)
        self.assertEqual(set(payload), {"question", "passages"})
        self.assertNotIn("El martes.", str(payload))
        self.assertEqual(payload["passages"][0]["id"], "P1")
        with self.assertRaisesRegex(ValueError, "Unknown candidate context"):
            candidate_payload(self.dataset.cases[0], ())

    def test_protocol_rejects_invalid_parameters_and_changed_dataset(self) -> None:
        dataset = complete_dataset()
        protocol = Protocol(
            dataset_sha256=canonical_hash(asdict(dataset)),
            model_manifest_sha256=text_hash("models"),
            generation_prompt_sha256=text_hash("generation"),
            judge_prompt_sha256=text_hash("judging"),
            calibration_sha256=text_hash("controls"),
            case_ids=tuple(case.case_id for case in dataset.cases),
            max_output_tokens=128,
            seed=42,
            bootstrap_samples=100,
            confidence_level=0.95,
        )
        for updates in (
            {"confidence_level": float("nan")},
            {"case_ids": ("reapertura", "reapertura")},
            {"selection_policy": "weighted_style"},
            {"max_output_tokens": True},
        ):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                replace(protocol, **updates)
        with self.assertRaisesRegex(ValueError, "pilot-only"):
            protocol.validate_dataset(self.dataset)
        protocol.validate_dataset(dataset)
        changed = replace(
            dataset,
            cases=(replace(dataset.cases[0], question="Otra pregunta"), *dataset.cases[1:]),
        )
        with self.assertRaisesRegex(ValueError, "dataset hash"):
            protocol.validate_dataset(changed)
        with self.assertRaisesRegex(ValueError, "every dataset case"):
            replace(protocol, case_ids=protocol.case_ids[:-1]).validate_dataset(dataset)


class CorpusPassageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = self.root / "data"
        self.source = self.data / "medio" / "puente.md"
        self.source.parent.mkdir(parents=True)
        self.source.write_text(
            "---\ntitle: Reapertura\npublished: 2026-11-16\n---\n\n"
            "El puente se reabrió el martes.\n\nPublicidad\n\nLa circulación es normal.\n",
            encoding="utf-8",
        )
        self.original = self.source.read_bytes()
        self.snapshot = self.root / "snapshot.json"
        write_manifest(self.snapshot, build_manifest(self.data))

    def test_loads_cleaned_passages_with_exact_offsets_dates_and_unchanged_sources(self) -> None:
        corpus = load_corpus(self.snapshot, self.data)
        article = next(iter(corpus.articles.values()))
        start = article.text.index("El puente")
        passage = article.passage("P1", start=start, end=start + len("El puente se reabrió el martes."))
        self.assertEqual(passage.text, "El puente se reabrió el martes.")
        self.assertEqual(passage.editorial_date, "2026-11-16")
        self.assertEqual(passage.date_provenance, "front_matter:published")
        self.assertNotIn("Publicidad", article.text)
        corpus.validate_passage(passage)
        self.assertEqual(self.source.read_bytes(), self.original)
        altered = replace(passage, text="x" * len(passage.text), text_sha256=text_hash("x" * len(passage.text)))
        with self.assertRaisesRegex(ValueError, "differs from verified"):
            corpus.validate_passage(altered)

    def test_missing_and_changed_sources_are_explicit_errors(self) -> None:
        self.source.rename(self.source.with_suffix(".missing"))
        with self.assertRaisesRegex(FileNotFoundError, "source file missing"):
            load_corpus(self.snapshot, self.data)
        self.source.write_text("changed bytes", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "differs from snapshot"):
            load_corpus(self.snapshot, self.data)

    def test_source_path_cannot_escape_through_a_symlink(self) -> None:
        outside = self.root / "outside.md"
        outside.write_bytes(self.original)
        self.source.rename(self.source.with_suffix(".original"))
        self.source.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "escapes the corpus"):
            load_corpus(self.snapshot, self.data)

    def test_every_duplicate_source_is_verified(self) -> None:
        duplicate = self.data / "otro" / "duplicado.md"
        duplicate.parent.mkdir()
        duplicate.write_bytes(self.original)
        write_manifest(self.snapshot, build_manifest(self.data))
        corpus = load_corpus(self.snapshot, self.data)
        article = next(iter(corpus.articles.values()))
        passage = article.passage("P1", source_path="otro/duplicado.md")
        self.assertEqual(passage.source, "otro")
        corpus.validate_passage(passage)
        duplicate.write_text("modified duplicate", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "differs from snapshot"):
            load_corpus(self.snapshot, self.data)

    def test_snapshot_metadata_and_passage_provenance_must_match(self) -> None:
        corpus = load_corpus(self.snapshot, self.data)
        article = next(iter(corpus.articles.values()))
        passage = article.passage("P1")
        with self.assertRaisesRegex(ValueError, "not in article"):
            corpus.validate_passage(replace(passage, source_path="otro/noticia.md"))
        with self.assertRaisesRegex(ValueError, "within the cleaned"):
            article.passage("P1", end=len(article.text) + 1)
        metadata = build_manifest(self.data)
        metadata["articles"][0]["sources"] = ["forged"]
        self.snapshot.write_text(json.dumps(metadata), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Snapshot id"):
            load_corpus(self.snapshot, self.data)


class ReferenceReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dataset = sample_dataset()
        self.result = {
            "facts": [
                {
                    "fact_id": "fecha",
                    "supported_by_reference_sources": True,
                    "answerable_from_case_context": True,
                    "reason": "La fecha está en el pasaje.",
                }
            ],
            "reference_covers_requested_parts": True,
            "expected_behavior_valid": True,
            "reason": "La referencia respeta la evidencia.",
        }

    def test_requires_support_answerability_and_exact_fact_coverage(self) -> None:
        reference = self.dataset.references[0]
        self.assertTrue(validate_review(self.result, reference))
        self.result["facts"][0]["supported_by_reference_sources"] = False
        self.assertFalse(validate_review(self.result, reference))
        self.result["facts"][0]["supported_by_reference_sources"] = True
        self.result["facts"][0]["answerable_from_case_context"] = False
        unavailable = replace(reference, facts=(replace(reference.facts[0], answerable=False),))
        self.assertTrue(validate_review(self.result, unavailable))
        self.assertFalse(validate_review(self.result, reference))
        self.result["facts"][0]["supported_by_reference_sources"] = 0
        with self.assertRaisesRegex(ValueError, "must be boolean"):
            validate_review(self.result, reference)
        self.result["facts"] = []
        with self.assertRaisesRegex(ValueError, "exactly the expected facts"):
            validate_review(self.result, reference)

    def test_review_cache_is_bound_to_inputs_and_rejected_reviews_do_not_certify(self) -> None:
        inputs = []

        def complete(request, **kwargs):
            payload = json.loads(request.data)
            inputs.append(json.loads(payload["messages"][1]["content"]))
            properties = payload["response_format"]["json_schema"]["schema"]["properties"]
            if "facts" in properties:
                fact_fields = properties["facts"]["items"]["properties"]
                flag = (
                    "supported_by_reference_sources"
                    if "supported_by_reference_sources" in fact_fields
                    else "answerable_from_case_context"
                )
                result = {
                    "facts": [
                        {"fact_id": fact["fact_id"], flag: fact[flag], "reason": fact["reason"]}
                        for fact in self.result["facts"]
                    ]
                }
            else:
                result = {key: value for key, value in self.result.items() if key != "facts"}
            completion = {
                "choices": [
                    {"finish_reason": "stop", "message": {"content": json.dumps(result)}}
                ]
            }
            return io.BytesIO(json.dumps(completion).encode())

        client = LocalJudgeClient()
        client.process = MagicMock()
        client.port = 12345
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch(
                "evaluation.synthesis.review_references.urlopen",
                side_effect=complete,
            ) as request:
                reviewed = review_references(self.dataset, root, client)
                self.assertEqual(reviewed.references[0].review.status, ReviewStatus.AI)
                review_references(self.dataset, root, client)
                self.assertEqual(request.call_count, 3)
                self.assertNotIn("case_context", inputs[0])
                self.assertNotIn("reference_sources", json.dumps(inputs[1]))
                self.assertNotIn("case_context", inputs[2])
                changed = replace(
                    self.dataset,
                    cases=(replace(self.dataset.cases[0], question="¿Cuándo abrió?"),),
                    references=(
                        replace(
                            self.dataset.references[0],
                            facts=(replace(self.dataset.references[0].facts[0], text="El jueves."),),
                        ),
                    ),
                )
                self.result["facts"][0]["supported_by_reference_sources"] = False
                with self.assertRaisesRegex(ValueError, "require correction"):
                    review_references(changed, root, client)
                self.assertEqual(request.call_count, 6)
                self.assertEqual(self.dataset.references[0].review.status, ReviewStatus.PENDING)


class DatasetFileTests(unittest.TestCase):
    def test_interrupted_atomic_write_preserves_previous_file(self) -> None:
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "record.json"
            atomic_write_json(path, {"original": True})
            with patch("evaluation.synthesis.dataset.os.replace", side_effect=OSError("interrupted")):
                with self.assertRaisesRegex(OSError, "interrupted"):
                    atomic_write_json(path, {"original": False})
            self.assertEqual(json.loads(path.read_text()), {"original": True})
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_selects_exact_paragraph_offsets_and_rejects_ambiguous_selectors(self) -> None:
        text = "Título\n\nLa localidad es O Rosal.\n\nHay tres viviendas afectadas."
        start, _ = _paragraph_offsets(text, "localidad")
        _, end = _paragraph_offsets(text, "tres viviendas")
        self.assertEqual(
            text[start:end], "La localidad es O Rosal.\n\nHay tres viviendas afectadas."
        )
        for anchor in ("no aparece", "a"):
            with self.subTest(anchor=anchor), self.assertRaisesRegex(ValueError, "one source"):
                _paragraph_offsets(text, anchor)

    def test_round_trip_separates_references_and_rejects_stale_pairs(self) -> None:
        dataset = sample_dataset()
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            save_dataset(root, dataset)
            self.assertEqual(load_dataset(root), dataset)
            cases = json.loads((root / "cases.json").read_text())
            self.assertNotIn("references", cases)
            self.assertNotIn("expected_behavior", (root / "cases.json").read_text())
            with self.assertRaisesRegex(FileExistsError, "already exists"):
                save_dataset(root, dataset)
            cases["cases"][0]["question"] = "Una pregunta modificada"
            (root / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "cases file hash"):
                load_dataset(root)

    def test_loader_rejects_unknown_fact_support(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            save_dataset(root, sample_dataset())
            path = root / "references.json"
            references = json.loads(path.read_text())
            references["references"][0]["facts"][0]["supporting_passage_ids"] = ["missing"]
            path.write_text(json.dumps(references), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Unknown reference support"):
                load_dataset(root)


if __name__ == "__main__":
    unittest.main()
