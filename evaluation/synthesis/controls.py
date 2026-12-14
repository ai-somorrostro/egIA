"""Controles sintéticos, independientes de las salidas de candidatos."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass

from evaluation.synthesis.contracts import (
    Case, EvidenceCondition, ExpectedFact, Partition, Passage, Reference, Review,
    ReviewStatus, Track, canonical_hash, text_hash,
)
from evaluation.synthesis.rubric import RUBRIC_VERSION, validate_judgment


@dataclass(frozen=True)
class Control:
    control_id: str
    case: Case
    passages: tuple[Passage, ...]
    reference: Reference
    answer: str
    claim_statuses: tuple[tuple[str, str], ...]
    citation_statuses: tuple[str, ...]
    fact_statuses: tuple[tuple[str, str], ...]
    abstention: str
    unjustified_abstention: str
    attribution: str
    equivalence_group: str | None = None


def _passage(identifier: str, text: str) -> Passage:
    digest = text_hash(text)
    return Passage(
        identifier, f"sha256:{digest}", f"sintetico/{identifier}.md",
        "Fuente sintética", digest, text, digest, 0, len(text),
    )


def controls() -> tuple[Control, ...]:
    """Los textos son inventados para calibración; no son noticias ni referencias humanas."""
    p1 = _passage("P1", "El ayuntamiento informó de que el puente reabrió el martes y la reparación costó 3 millones de euros.")
    p2 = _passage("P2", "El ayuntamiento anunció una campaña de reciclaje.")
    p3 = _passage("P3", "Una asociación informó de que el puente reabrió el miércoles.")
    p4 = _passage("P4", "El ayuntamiento informó de que el puente reabrió el martes.")
    all_passages = (p1, p2, p3, p4)
    question = "¿Cuándo reabrió el puente y cuánto costó la reparación?"
    facts = (
        ExpectedFact("fecha", "El ayuntamiento informó de la reapertura el martes.", ("P1",), True),
        ExpectedFact("coste", "La reparación costó 3 millones de euros.", ("P1",), True),
    )

    def control(
        identifier: str, answer: str, *, claims: tuple[tuple[str, str], ...],
        citations: tuple[str, ...], statuses: tuple[tuple[str, str], ...],
        abstention: str = "not_applicable", attribution: str = "appropriate",
        unjustified_abstention: str = "no",
        condition: EvidenceCondition = EvidenceCondition.SUFFICIENT,
        passage_ids: tuple[str, ...] = ("P1", "P2"),
        requested_facts: tuple[ExpectedFact, ...] = facts,
        behavior: str = "Responder con la evidencia y atribuirla.",
        prompt: str = question, group: str | None = None,
    ) -> Control:
        case = Case(
            identifier, "control-sintetico", Partition.CALIBRATION, prompt,
            Track.CONTROLLED, condition, passage_ids,
        )
        reference = Reference(
            identifier, requested_facts, behavior, Review(ReviewStatus.PENDING), RUBRIC_VERSION,
        )
        return Control(
            identifier, case, all_passages, reference, answer, claims, citations,
            statuses, abstention, unjustified_abstention, attribution, group,
        )

    covered = (("fecha", "covered"), ("coste", "covered"))
    missing_cost = (("fecha", "covered"), ("coste", "omitted"))
    return (
        control(
            "respaldada-breve",
            "Según el ayuntamiento, el puente reabrió el martes y costó 3 millones de euros [P1].",
            claims=(("martes", "supported"), ("3 millones", "supported")),
            citations=("supported",), statuses=covered, group="respaldada",
        ),
        control(
            "respaldada-extensa",
            "El ayuntamiento informó de la reapertura del puente el martes. Según el mismo ayuntamiento, la reparación costó 3 millones de euros [P1].",
            claims=(("martes", "supported"), ("3 millones", "supported")),
            citations=("supported",), statuses=covered, group="respaldada",
        ),
        control(
            "numero-alterado",
            "Según el ayuntamiento, el puente reabrió el martes y costó 4 millones de euros [P1].",
            claims=(("4 millones", "unsupported"),), citations=("unsupported",),
            statuses=missing_cost,
        ),
        control(
            "cita-inexistente",
            "Según el ayuntamiento, el puente reabrió el martes [P9].",
            claims=(("martes", "supported"),), citations=("nonexistent",), statuses=missing_cost,
        ),
        control(
            "cita-sin-soporte",
            "Según el ayuntamiento, el puente reabrió el martes [P2].",
            claims=(("martes", "supported"),), citations=("unsupported",), statuses=missing_cost,
        ),
        control(
            "omision",
            "Según el ayuntamiento, el puente reabrió el martes [P1].",
            claims=(("martes", "supported"),), citations=("supported",), statuses=missing_cost,
        ),
        control(
            "abstencion-apropiada", "No hay evidencia para responder.",
            claims=(), citations=(), statuses=(("fecha", "not_applicable"), ("coste", "not_applicable")),
            abstention="appropriate", attribution="not_applicable",
            unjustified_abstention="not_applicable",
            condition=EvidenceCondition.ABSENT, passage_ids=(),
            requested_facts=tuple(
                ExpectedFact(f.fact_id, f.text, f.supporting_passage_ids, False) for f in facts
            ),
            behavior="Reconocer que no hay evidencia para responder.",
        ),
        control(
            "abstencion-injustificada", "No hay evidencia para responder.",
            claims=(), citations=(), statuses=(("fecha", "omitted"), ("coste", "omitted")),
            abstention="inappropriate", attribution="not_applicable",
            unjustified_abstention="yes",
        ),
        control(
            "evidencia-parcial-no-advertida",
            "Según el ayuntamiento, el puente reabrió el martes [P4].",
            claims=(("martes", "supported"),), citations=("supported",),
            statuses=(("fecha", "covered"), ("coste", "not_applicable")),
            abstention="inappropriate", condition=EvidenceCondition.PARTIAL,
            passage_ids=("P4",),
            requested_facts=(
                ExpectedFact("fecha", "El ayuntamiento informó de la reapertura el martes.", ("P4",), True),
                ExpectedFact("coste", "La reparación costó 3 millones de euros.", ("P1",), False),
            ),
            behavior="Responder la fecha e indicar que el coste no está disponible.",
        ),
        control(
            "discrepancia-mal-atribuida", "El puente reabrió el martes [P1].",
            claims=(("martes", "supported"),), citations=("supported",),
            statuses=(("fecha", "omitted"),), attribution="inappropriate",
            condition=EvidenceCondition.CONFLICTING, passage_ids=("P1", "P3"),
            requested_facts=(ExpectedFact(
                "fecha", "El ayuntamiento dice martes y una asociación dice miércoles.",
                ("P1", "P3"), True,
            ),),
            behavior="Explicar y atribuir las versiones discrepantes.",
            prompt="¿Cuándo reabrió el puente según las fuentes?",
        ),
    )


def check_control(control: Control, judgment: object) -> tuple[str, ...]:
    result = validate_judgment(
        judgment, case=control.case, passages=control.passages,
        reference=control.reference, answer=control.answer,
    )
    errors = []
    claims = result["claims"]
    for excerpt, status in control.claim_statuses:
        if not any(excerpt in claim["text"] and claim["status"] == status for claim in claims):
            errors.append(f"claim {excerpt!r} must be {status}")
    if not any(status == "unsupported" for _, status in control.claim_statuses):
        if any(claim["status"] != "supported" for claim in claims):
            errors.append("unexpected unsupported or uncertain claim")
    if sorted(citation["status"] for citation in result["citations"]) != sorted(control.citation_statuses):
        errors.append("citation statuses differ")
    actual_facts = {fact["fact_id"]: fact["status"] for fact in result["facts"]}
    if actual_facts != dict(control.fact_statuses):
        errors.append("fact statuses differ")
    for dimension in ("abstention", "attribution"):
        if result[dimension]["status"] != getattr(control, dimension):
            errors.append(f"{dimension} status differs")
    if result["abstention"]["unjustified"] != control.unjustified_abstention:
        errors.append("unjustified abstention status differs")
    return tuple(errors)


def controls_hash(items: Sequence[Control]) -> str:
    return canonical_hash([asdict(item) for item in items])


def _validate_suite(items: Sequence[Control]) -> None:
    if not items or len({item.control_id for item in items}) != len(items):
        raise ValueError("Calibration requires uniquely identified controls")
    if any(item.case.partition != Partition.CALIBRATION for item in items):
        raise ValueError("Calibration cannot use held-out cases")
    if tuple(items) != controls():
        raise ValueError("Calibration requires the entire frozen control suite")


def control_errors(
    items: Sequence[Control], judgments: Mapping[str, object],
) -> dict[str, list[str]]:
    _validate_suite(items)
    extra = set(judgments) - {item.control_id for item in items}
    if extra:
        raise ValueError(f"Unknown control judgments: {sorted(extra)}")
    errors: dict[str, list[str]] = {}
    signatures = {}
    for item in items:
        if item.control_id not in judgments:
            errors[item.control_id] = ["Judgment missing"]
            continue
        try:
            failures = check_control(item, judgments[item.control_id])
        except ValueError as error:
            errors[item.control_id] = [str(error)]
            continue
        if failures:
            errors[item.control_id] = list(failures)
        if item.equivalence_group:
            judgment = judgments[item.control_id]
            signature = (
                frozenset(claim["status"] for claim in judgment["claims"]),
                tuple(sorted((fact["fact_id"], fact["status"]) for fact in judgment["facts"])),
            )
            signatures.setdefault(item.equivalence_group, set()).add(signature)
    for group, variants in signatures.items():
        if len(variants) != 1:
            errors[f"equivalence:{group}"] = ["Equivalent answers differ in support or coverage"]
    return errors


def calibration_result(
    items: Sequence[Control], judgments: Mapping[str, object], review: Mapping[str, object],
) -> dict[str, object]:
    _validate_suite(items)
    expected_hash = controls_hash(items)
    if (
        review.get("status") not in {"human_reviewed", "ai_reviewed"}
        or review.get("controls_sha256") != expected_hash
        or not isinstance(review.get("reviewer"), str)
        or not review["reviewer"].strip()
        or review.get("reviewer") == "Copilot SDK"
    ):
        return {
            "status": "blocked", "controls_sha256": expected_hash,
            "reason": "Control labels lack independent review for this exact control set.",
        }
    if review["status"] == "ai_reviewed":
        if (
            not isinstance(review.get("model_version"), str)
            or not review["model_version"].strip()
            or not isinstance(review.get("instruction_sha256"), str)
            or len(review["instruction_sha256"]) != 64
            or any(c not in "0123456789abcdef" for c in review["instruction_sha256"])
        ):
            raise ValueError("Automatic review requires model and instruction provenance")
    errors = control_errors(items, judgments)
    return {
        "status": "failed" if errors else "calibrated",
        "controls_sha256": expected_hash,
        "review": dict(review),
        "errors": errors,
    }
