"""Main RAG + Google Fact Check query endpoint for the egIA web portal."""

from __future__ import annotations

import json
import logging
import os
import urllib.request

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status

from api.dependencies import get_pipeline_service
from api.schemas import QueryRequest, QueryResponse
from api.services.pipeline import QueryPipelineService

logger = logging.getLogger("egia.api.query")

LOGSTASH_URL = os.getenv("LOGSTASH_URL", "http://192.168.136.210:5050")

router = APIRouter(prefix="/api/v1", tags=["query"])


def _send_question_to_logstash(payload_data: dict) -> None:
    """Send the chatbot query payload to Logstash without blocking the response."""
    try:
        body = json.dumps({**payload_data, "source": "egia-api"}).encode("utf-8")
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


@router.post(
    "/query",
    response_model=QueryResponse,
    summary="Responder una pregunta comparando embeddings en Elasticsearch y verificando con Google Fact Check",
)
def query_news(
    payload: QueryRequest,
    background_tasks: BackgroundTasks,
    pipeline: QueryPipelineService = Depends(get_pipeline_service),
) -> QueryResponse:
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
