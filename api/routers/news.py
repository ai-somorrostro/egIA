"""Structured news catalog and PostgreSQL retrieval endpoints for the portal."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from api.config import APISettings
from api.dependencies import get_settings
from api.schemas import (
    ArticleDetailResponse,
    ArticleSearchItem,
    DailyArticleItem,
    MediaStatsItem,
)
from storage.postgres.db import get_connection
from storage.postgres.queries import (
    get_article_detail,
    get_daily_articles_report,
    get_media_stats,
    search_articles_fulltext,
)

router = APIRouter(prefix="/api/v1/news", tags=["news"])


def _open_pg_connection(settings: APISettings) -> Any:
    try:
        settings.postgres.connect_kwargs()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PostgreSQL no está configurado en el entorno.",
        ) from exc
    try:
        return get_connection(settings.postgres)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"No se pudo conectar con PostgreSQL: {exc}",
        ) from exc


@router.get("/daily", response_model=list[DailyArticleItem], summary="Noticias del día")
def daily_news(
    target_date: date | None = Query(default=None, description="Fecha YYYY-MM-DD"),
    media: str | None = Query(default=None, description="Slug del medio"),
    topic: str | None = Query(default=None, description="Slug de la temática"),
    limit: int = Query(default=50, ge=1, le=200),
    settings: APISettings = Depends(get_settings),
) -> list[DailyArticleItem]:
    kwargs: dict[str, Any] = {"target_date": target_date, "limit": limit}
    if media:
        kwargs["media_slug"] = media
    if topic:
        kwargs["topic_slug"] = topic
    with _open_pg_connection(settings) as conn:
        rows = get_daily_articles_report(conn, **kwargs)
    return [DailyArticleItem(**row) for row in rows]


@router.get("/media", response_model=list[MediaStatsItem], summary="Estadísticas por medio")
def media_catalog(
    settings: APISettings = Depends(get_settings),
) -> list[MediaStatsItem]:
    with _open_pg_connection(settings) as conn:
        rows = get_media_stats(conn)
    return [MediaStatsItem(**row) for row in rows]


@router.get("/search", response_model=list[ArticleSearchItem], summary="Búsqueda léxica en PostgreSQL")
def search_news(
    q: str = Query(..., min_length=2, max_length=200, description="Texto a buscar en español"),
    media: str | None = Query(default=None),
    topic: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    settings: APISettings = Depends(get_settings),
) -> list[ArticleSearchItem]:
    with _open_pg_connection(settings) as conn:
        rows = search_articles_fulltext(
            conn,
            q,
            media_slug=media,
            topic_slug=topic,
            limit=limit,
        )
    return [ArticleSearchItem(**row) for row in rows]


@router.get(
    "/articles/{article_id}",
    response_model=ArticleDetailResponse,
    summary="Detalle completo de un artículo, autores y fact-checks",
)
def article_detail(
    article_id: str,
    settings: APISettings = Depends(get_settings),
) -> ArticleDetailResponse:
    with _open_pg_connection(settings) as conn:
        row = get_article_detail(conn, article_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Artículo '{article_id}' no encontrado.",
        )
    return ArticleDetailResponse(**row)
