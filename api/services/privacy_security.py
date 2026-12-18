"""Privacy, PII redaction, retention purge, prompt-injection defense, and rate limiting."""

from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any

AI_INTERACTION_NOTICE = (
    "Estás hablando con un asistente de IA. Puede cometer errores. "
    "Contrasta siempre la información con las fuentes originales."
)

DEFAULT_RETENTION_DAYS = int(os.getenv("QUERY_LOG_RETENTION_DAYS", "30"))
DEFAULT_DATA_CONTROLLER = os.getenv(
    "PRIVACY_DATA_CONTROLLER",
    "Equipo egIA (Nicolás Pascual de Lallana, Ibai Bonilla y Ander Arias — Centro de Formación Somorrostro)",
)

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[EMAIL]",
    ),
    (
        "iban",
        re.compile(r"\b[A-Z]{2}\d{2}(?:\s?\d{4}){3,6}\b", re.IGNORECASE),
        "[IBAN]",
    ),
    (
        "dni_nie",
        re.compile(r"\b(?:\d{8}[-\s]?[A-HJ-NP-TV-Z]|[XYZ]\d{7}[-\s]?[A-HJ-NP-TV-Z])\b", re.IGNORECASE),
        "[DNI_NIE]",
    ),
    (
        "phone",
        re.compile(r"(?:\+34[\s-]?)?\b[6789]\d{2}(?:[\s-]?\d{2,3}){2,3}\b"),
        "[TELEFONO]",
    ),
    (
        "ipv4",
        re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
        "[IP]",
    ),
)

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?"),
    re.compile(r"(?i)ignora\s+(?:todas?\s+)?(?:las\s+)?instrucciones\s+anteriores"),
    re.compile(r"(?i)olvida\s+(?:todo\s+)?lo\s+anterior"),
    re.compile(r"(?i)(?:system\s*prompt|developer\s*message|<\|im_start\|>|<\|system\|>)"),
    re.compile(r"(?i)(?:reveal|print|show|muestra|revela)\s+(?:your|the|tus|las)\s+(?:secrets?|api[_\s]?keys?|claves?|contraseñ?as?)"),
)


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Redact common PII (email, IBAN, DNI/NIE, Spanish phone, IPv4) from ``text``."""
    sanitized = text
    redacted_types: list[str] = []
    for pii_type, pattern, placeholder in _PII_PATTERNS:
        if pattern.search(sanitized):
            sanitized = pattern.sub(placeholder, sanitized)
            redacted_types.append(pii_type)
    return sanitized, redacted_types


def pseudonymize_identifier(value: str, *, salt: str | None = None) -> str:
    """Compute a non-reversible salted SHA-256 digest for correlation without storing raw IDs."""
    day_salt = salt or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    secret_salt = os.getenv("EGIA_LOG_SALT", day_salt)
    return hashlib.sha256(f"{secret_salt}::{value}".encode("utf-8")).hexdigest()[:24]


def detect_prompt_injection(text: str) -> bool:
    """Return True if ``text`` contains common prompt-injection directives."""
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def sanitize_untrusted_context(text: str) -> str:
    """Neutralize directive-like prompt-injection strings inside scraped news text."""
    cleaned = text
    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("[contenido-filtrado]", cleaned)
    return cleaned


def append_sanitized_query_log(
    log_path: Path,
    *,
    question: str,
    media: list[str] | None = None,
    topic: str | None = None,
    timestamp: datetime | None = None,
) -> dict[str, Any]:
    """Append a PII-redacted, IP-free query audit entry to ``log_path`` (JSONL)."""
    ts = (timestamp or datetime.now(timezone.utc)).astimezone(timezone.utc)
    sanitized_q, redacted_types = redact_pii(question)
    entry: dict[str, Any] = {
        "timestamp": ts.isoformat(),
        "query_hash": pseudonymize_identifier(question),
        "question_redacted": sanitized_q,
        "pii_redacted": redacted_types,
        "media_filter": list(media or []),
        "topic_filter": topic,
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def purge_expired_query_logs(
    log_path: Path,
    *,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    now_utc: datetime | None = None,
) -> dict[str, int]:
    """Delete JSONL query log entries older than ``retention_days``."""
    if not log_path.exists():
        return {"before": 0, "kept": 0, "purged": 0}
    cutoff = (now_utc or datetime.now(timezone.utc)) - timedelta(days=retention_days)
    kept_lines: list[str] = []
    before = 0
    purged = 0

    for line in log_path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw:
            continue
        before += 1
        try:
            row = json.loads(raw)
            ts = datetime.fromisoformat(str(row["timestamp"]).replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            if ts >= cutoff:
                kept_lines.append(raw)
            else:
                purged += 1
        except (ValueError, KeyError, TypeError):
            # Drop malformed entries during purge
            purged += 1

    tmp = log_path.with_suffix(".jsonl.tmp")
    tmp.write_text("\n".join(kept_lines) + ("\n" if kept_lines else ""), encoding="utf-8")
    tmp.replace(log_path)
    return {"before": before, "kept": len(kept_lines), "purged": purged}


@dataclass
class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by hashed client ID."""

    max_requests: int = 60
    window_seconds: int = 60

    def __post_init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def allow(self, client_key: str, *, now: float | None = None) -> tuple[bool, int]:
        """Return ``(allowed, retry_after_seconds)``."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            bucket = self._buckets.setdefault(client_key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (ts - bucket[0])) + 1)
                return False, retry_after
            bucket.append(ts)
            return True, 0


def build_privacy_notice_payload() -> dict[str, Any]:
    """Return structured RGPD & AI transparency metadata exposed by ``GET /api/v1/privacy``."""
    return {
        "ai_notice": AI_INTERACTION_NOTICE,
        "data_controller": DEFAULT_DATA_CONTROLLER,
        "stored_data": [
            "Texto de consulta tras redacción automática de PII (emails, teléfonos, DNI/NIE, IBAN e IP)",
            "Filtros aplicados (medios, temática, fechas) y métricas operativas de latencia",
        ],
        "not_stored": [
            "Dirección IP en claro del usuario",
            "Cookies de seguimiento o identificadores personales",
        ],
        "purpose": "Depuración técnica, análisis de calidad de recuperación y mejora del asistente.",
        "retention_days": DEFAULT_RETENTION_DAYS,
        "purge_mechanism": "Purga programada mediante `python -m api.services.privacy_security --purge`.",
        "news_sources_policy": (
            "En la respuesta se muestran extractos breves y enlace al medio original; "
            "no se reproducen artículos completos en el chatbot."
        ),
        "rights": "Acceso, rectificación, supresión y limitación del tratamiento ante el responsable indicado.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="egIA query log retention purge utility.")
    parser.add_argument("--purge", action="store_true", help="Purge expired query audit logs.")
    parser.add_argument(
        "--log-path",
        type=Path,
        default=Path(os.getenv("QUERY_AUDIT_LOG_PATH", "ingest/logs/query_audit.jsonl")),
    )
    parser.add_argument("--retention-days", type=int, default=DEFAULT_RETENTION_DAYS)
    args = parser.parse_args(argv)

    if args.purge:
        res = purge_expired_query_logs(args.log_path, retention_days=args.retention_days)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
