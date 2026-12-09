"""Main RAG + Google Fact Check query endpoint for the egIA web portal."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from api.dependencies import get_pipeline_service
from api.schemas import QueryRequest, QueryResponse
from api.services.pipeline import QueryPipelineService

logger = logging.getLogger("egia.api.query")

router = APIRouter(prefix="/api/v1", tags=["query"])


@router.post(
    "/query",
    response_model=QueryResponse,
    summary="Responder una pregunta comparando embeddings en Elasticsearch y verificando con Google Fact Check",
)
def query_news(
    payload: QueryRequest,
    pipeline: QueryPipelineService = Depends(get_pipeline_service),
) -> QueryResponse:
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
