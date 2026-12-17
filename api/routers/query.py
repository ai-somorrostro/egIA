"""Main RAG + Google Fact Check query endpoint for the egIA web portal."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import urllib.request

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status

from api.dependencies import get_pipeline_service
from api.schemas import QueryRequest, QueryResponse
from api.services.pipeline import QueryPipelineService
from api.services.privacy_security import (
    SlidingWindowRateLimiter,
    append_sanitized_query_log,
    build_privacy_notice_payload,
    pseudonymize_identifier,
    redact_pii,
)

logger = logging.getLogger("egia.api.query")

LOGSTASH_URL = os.getenv("LOGSTASH_URL", "http://192.168.136.210:5050")
_RATE_LIMITER = SlidingWindowRateLimiter(
    max_requests=int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "60")),
    window_seconds=int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")),
)

router = APIRouter(prefix="/api/v1", tags=["query"])


def get_rate_limiter() -> SlidingWindowRateLimiter:
    """Return the active sliding-window rate limiter instance."""
    return _RATE_LIMITER


def _sanitize_logstash_payload(payload_data: dict) -> dict:
    """Redact PII and attach correlation hash before sending query telemetry."""
    sanitized = dict(payload_data)
    raw_q = str(sanitized.get("question") or "")
    clean_q, pii_types = redact_pii(raw_q)
    sanitized["question"] = clean_q
    sanitized["pii_redacted"] = pii_types
    sanitized["query_hash"] = pseudonymize_identifier(raw_q)
    sanitized["logged_at"] = datetime.now(timezone.utc).isoformat()
    return sanitized


def _send_question_to_logstash(payload_data: dict) -> None:
    """Send the PII-sanitized chatbot query payload to Logstash without blocking."""
    sanitized = _sanitize_logstash_payload(payload_data)
    audit_path = os.getenv("QUERY_AUDIT_LOG_PATH", "").strip()
    if audit_path:
        try:
            append_sanitized_query_log(
                Path(audit_path),
                question=str(payload_data.get("question") or ""),
                media=payload_data.get("media"),
                topic=payload_data.get("topic"),
            )
        except Exception as exc:
            logger.warning("Failed to append local query audit log: %s", exc)
    try:
        body = json.dumps({**sanitized, "source": "egia-api"}).encode("utf-8")
        req = urllib.request.Request(
            LOGSTASH_URL,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=2.0):
            pass
    except Exception as exc:
        logger.warning("Failed to send chatbot query to Logstash: %s", exc)


@router.get(
    "/privacy",
    summary="Aviso de privacidad, retención de consultas y transparencia de IA",
)
def privacy_notice() -> dict:
    return build_privacy_notice_payload()


@router.post(
    "/query",
    response_model=QueryResponse,
    summary="Responder una pregunta comparando embeddings en Elasticsearch y verificando con Google Fact Check",
)
def query_news(
    payload: QueryRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    pipeline: QueryPipelineService = Depends(get_pipeline_service),
    rate_limiter: SlidingWindowRateLimiter = Depends(get_rate_limiter),
) -> QueryResponse:
    client_ip = request.client.host if request.client else "unknown"
    allowed, retry_after = rate_limiter.allow(pseudonymize_identifier(client_ip))
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Has superado el límite temporal de consultas. Inténtalo de nuevo en unos segundos.",
            headers={"Retry-After": str(retry_after)},
        )

    background_tasks.add_task(
        _send_question_to_logstash,
        payload.model_dump(mode="json"),
    )
    try:
        return pipeline.handle_query(payload)
    except RuntimeError as exc:
        logger.exception("Upstream service error processing query: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Servicio de recuperación o inferencia no disponible: {exc}",
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected error processing query: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno al procesar la consulta.",
        ) from exc
