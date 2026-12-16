"""Health and readiness endpoints for egIA API and downstream services."""

from __future__ import annotations

import requests
from fastapi import APIRouter, Depends

from api.dependencies import AppContainer, get_container
from api.schemas import HealthDependency, HealthResponse
from storage.elastic.sync import check_elasticsearch_health
from storage.postgres.db import get_connection

router = APIRouter(tags=["health"])


def _check_vllm_embeddings(container: AppContainer) -> HealthDependency:
    base = container.settings.embedding.base_url.rstrip("/")
    health_url = base[:-3] + "/health" if base.endswith("/v1") else f"{base}/health"
    try:
        headers = {}
        if container.settings.embedding.api_key:
            headers["Authorization"] = f"Bearer {container.settings.embedding.api_key}"
        resp = requests.get(health_url, headers=headers, timeout=3)
        if resp.status_code == 200:
            return HealthDependency(
                status="ok",
                detail={"model": container.settings.embedding.model, "endpoint": health_url},
            )
        return HealthDependency(status="degraded", detail=f"HTTP {resp.status_code}")
    except Exception as exc:
        return HealthDependency(status="error", detail=str(exc))


def _check_llm(container: AppContainer) -> HealthDependency:
    base = container.settings.llm.base_url.rstrip("/")
    models_url = f"{base}/models" if base.endswith("/v1") else f"{base}/v1/models"
    try:
        headers = {}
        if container.settings.llm.api_key:
            headers["Authorization"] = f"Bearer {container.settings.llm.api_key}"
        resp = requests.get(models_url, headers=headers, timeout=3)
        if resp.status_code == 200:
            return HealthDependency(
                status="ok",
                detail={"model": container.settings.llm.model, "endpoint": models_url},
            )
        return HealthDependency(status="degraded", detail=f"HTTP {resp.status_code}")
    except Exception as exc:
        return HealthDependency(status="error", detail=str(exc))


def _check_elasticsearch(container: AppContainer) -> HealthDependency:
    try:
        info = check_elasticsearch_health(
            index_name=container.settings.elastic.index_name,
            es_client=container.es_client,
        )
        es_status = info.get("status")
        status = "ok" if es_status in {"green", "yellow"} and info.get("index_exists") else "degraded"
        return HealthDependency(status=status, detail=info)
    except Exception as exc:
        return HealthDependency(status="error", detail=str(exc))


def _check_postgres(container: AppContainer) -> HealthDependency:
    pg_cfg = container.settings.postgres
    try:
        pg_cfg.connect_kwargs()
    except ValueError:
        return HealthDependency(status="not_configured", detail="EGIA_POSTGRES_PASSWORD no configurada")

    try:
        with get_connection(pg_cfg) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM articles;")
                row = cur.fetchone()
        return HealthDependency(
            status="ok",
            detail={"host": pg_cfg.host, "dbname": pg_cfg.dbname, "articles_count": int(row[0]) if row else 0},
        )
    except Exception as exc:
        return HealthDependency(status="error", detail=str(exc))


def _check_fact_check(container: AppContainer) -> HealthDependency:
    if not container.settings.fact_check.api_key:
        return HealthDependency(
            status="not_configured",
            detail="GOOGLE_FACT_CHECK_API_KEY no configurada",
        )
    return HealthDependency(
        status="ok",
        detail={
            "base_url": container.settings.fact_check.base_url,
            "language": container.settings.fact_check.language_code,
        },
    )


@router.get("/health", response_model=HealthResponse, summary="Estado de salud rápido")
@router.get(
    "/api/v1/health",
    response_model=HealthResponse,
    summary="Estado de salud detallado de la API y dependencias",
)
def health_check(
    container: AppContainer = Depends(get_container),
) -> HealthResponse:
    deps = {
        "elasticsearch": _check_elasticsearch(container),
        "embeddings_vllm": _check_vllm_embeddings(container),
        "llm_synthesis": _check_llm(container),
        "postgres": _check_postgres(container),
        "google_fact_check": _check_fact_check(container),
    }
    core_ok = deps["elasticsearch"].status == "ok" and deps["embeddings_vllm"].status == "ok"
    return HealthResponse(
        status="ok" if core_ok else "degraded",
        service=container.settings.title,
        version=container.settings.version,
        dependencies=deps,
    )
