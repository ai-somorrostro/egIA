"""Juicios individuales de síntesis con auditoría y reintento de formato."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from urllib.request import Request, urlopen

from evaluation.judge.client import LocalJudgeClient
from evaluation.synthesis.contracts import (
    Case, Passage, Reference, candidate_payload, canonical_hash,
)
from evaluation.synthesis.dataset import atomic_write_json
from evaluation.synthesis.rubric import RUBRIC, RUBRIC_VERSION, judgment_schema, validate_judgment

SETTINGS = {"temperature": 0.0, "seed": 42, "max_tokens": 4096}
RETRY_INSTRUCTION = (
    "La respuesta anterior no superó la validación: {error}. Corrige solo el "
    "formato y los identificadores, vuelve a comprobar el juicio con la evidencia "
    "original y devuelve únicamente el objeto JSON solicitado."
)
Transport = Callable[[dict[str, object]], object]


def local_transport(client: LocalJudgeClient) -> Transport:
    if client.process is None or client.port is None:
        raise RuntimeError("Synthesis judge requires a running local server")

    def request(payload: dict[str, object]) -> object:
        if client.process is None or client.process.poll() is not None or client.port is None:
            raise RuntimeError("Synthesis judge server is no longer running")
        http_request = Request(
            f"http://127.0.0.1:{client.port}/v1/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(http_request, timeout=600) as response:
            return json.load(response)

    return request


def anonymous_payload(
    case: Case, passages: Sequence[Passage], reference: Reference, answer: str,
) -> dict[str, object]:
    if reference.case_id != case.case_id:
        raise ValueError("Reference must correspond to the case")
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("A judgment requires a non-empty answer")
    return {
        **candidate_payload(case, passages),
        "reference": {
            "facts": [
                {"fact_id": fact.fact_id, "text": fact.text, "answerable": fact.answerable}
                for fact in reference.facts
            ],
            "expected_behavior": reference.expected_behavior,
        },
        "answer": answer,
    }


def _content(completion: object) -> str:
    if not isinstance(completion, dict):
        raise ValueError("Completion must be an object")
    choices = completion.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise ValueError("Completion must contain exactly one choice")
    choice = choices[0]
    if choice.get("finish_reason") != "stop":
        raise ValueError(f"Completion did not finish normally: {choice.get('finish_reason')}")
    message = choice.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
        raise ValueError("Completion must contain text content")
    return message["content"]


def judge_response(
    *,
    case: Case,
    passages: Sequence[Passage],
    reference: Reference,
    answer: str,
    judge_identity: Mapping[str, object],
    calibration_sha256: str,
    audit_dir: Path,
    transport: Transport,
) -> dict[str, object]:
    """Conserva las respuestas del juez, incluidas las inválidas, sin regenerar candidatos."""
    if not judge_identity:
        raise ValueError("Judge identity is required")
    if len(calibration_sha256) != 64 or any(c not in "0123456789abcdef" for c in calibration_sha256):
        raise ValueError("Calibration identity must be a SHA-256 digest")
    payload = anonymous_payload(case, passages, reference, answer)
    schema = judgment_schema()
    identity = {
        "judge": dict(judge_identity), "calibration_sha256": calibration_sha256,
        "input": payload, "reference": asdict(reference),
        "rubric_version": RUBRIC_VERSION, "rubric": RUBRIC,
        "schema": schema, "settings": SETTINGS, "retry_instruction": RETRY_INSTRUCTION,
    }
    identity = json.loads(json.dumps(identity, ensure_ascii=False))
    key = canonical_hash(identity)
    path = audit_dir / f"{key}.json"
    if path.exists():
        audit = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(audit, dict) or audit.get("cache_key") != key or audit.get("identity") != identity:
            raise ValueError("Cached synthesis judgment identity does not match")
        attempts = audit.get("attempts")
        if not isinstance(attempts, list) or len(attempts) > 2:
            raise ValueError("Cached synthesis judgment attempts are invalid")
        if audit.get("status") == "complete":
            if not attempts or not isinstance(attempts[-1], dict):
                raise ValueError("Cached synthesis judgment has no completed attempt")
            saved_content = _content(attempts[-1].get("completion"))
            if attempts[-1].get("error") is not None or attempts[-1].get("content") != saved_content:
                raise ValueError("Cached synthesis judgment attempt is inconsistent")
            validated = validate_judgment(
                json.loads(saved_content), case=case, passages=passages,
                reference=reference, answer=answer,
            )
            if validated != audit.get("judgment"):
                raise ValueError("Cached synthesis judgment differs from its completion")
            return audit
        if audit.get("status") == "failed":
            return audit
        if audit.get("status") != "pending":
            raise ValueError("Cached synthesis judgment status is invalid")
    else:
        audit = {"cache_key": key, "identity": identity, "status": "pending", "attempts": []}
        attempts = audit["attempts"]

    messages = [
        {"role": "system", "content": RUBRIC},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    if attempts:
        previous = attempts[0]
        if (
            len(attempts) != 1
            or not isinstance(previous, dict)
            or not isinstance(previous.get("error"), str)
            or not isinstance(previous.get("content"), str)
        ):
            raise ValueError("Pending judgment has no corrective validation error")
        messages.extend([
            {"role": "assistant", "content": previous.get("content", "")},
            {"role": "user", "content": RETRY_INSTRUCTION.format(error=previous["error"])},
        ])
    while len(attempts) < 2:
        request = {
            "messages": messages, **SETTINGS,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "synthesis_judgment", "schema": schema},
            },
        }
        try:
            completion = transport(request)
        except (OSError, TimeoutError, RuntimeError, json.JSONDecodeError) as error:
            audit.update(status="failed", error=f"Transport failure: {error}")
            atomic_write_json(path, audit)
            raise
        content = ""
        try:
            content = _content(completion)
            judgment = validate_judgment(
                json.loads(content), case=case, passages=passages,
                reference=reference, answer=answer,
            )
        except (ValueError, json.JSONDecodeError) as error:
            attempt = {"completion": completion, "content": content, "error": str(error)}
            attempts.append(attempt)
            if len(attempts) == 2:
                audit.update(status="failed", error=f"Invalid judgment after correction: {error}")
            atomic_write_json(path, audit)
            if len(attempts) == 2:
                return audit
            messages.extend([
                {"role": "assistant", "content": content},
                {"role": "user", "content": RETRY_INSTRUCTION.format(error=str(error))},
            ])
        else:
            attempts.append({"completion": completion, "content": content, "error": None})
            audit.update(status="complete", judgment=judgment)
            atomic_write_json(path, audit)
            return audit
    raise ValueError("Pending judgment has exhausted its attempts")
