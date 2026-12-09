"""FastAPI application entrypoint for the egIA API."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.config import APISettings
from api.dependencies import AppContainer
from api.routers.health import router as health_router
from api.routers.news import router as news_router
from api.routers.query import router as query_router


def create_app(
    *,
    settings: APISettings | None = None,
    container: AppContainer | None = None,
) -> FastAPI:
    """Build and configure the FastAPI instance."""
    resolved_settings = container.settings if container is not None else (settings or APISettings.from_env())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owns_container = container is None
        active = container or AppContainer.from_settings(resolved_settings)
        app.state.container = active
        try:
            yield
        finally:
            if owns_container:
                active.close()

    app = FastAPI(
        title=resolved_settings.title,
        version=resolved_settings.version,
        description=(
            "Infraestructura API de egIA: embeddings de preguntas, búsqueda vectorial en "
            "Elasticsearch, síntesis de consenso entre medios, verificación con Google Fact Check "
            "y enriquecimiento de fuentes desde PostgreSQL."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health_router)
    app.include_router(query_router)
    app.include_router(news_router)
    return app


app = create_app()
