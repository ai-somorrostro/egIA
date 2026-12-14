"""OpenAI-compatible LLM tool wrapping the Google Fact Check Tools API."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from api.config import FactCheckConfig
from api.schemas import FactCheckClaim
from api.services.fact_check import GoogleFactCheckClient, _compact_fact_check_query

GOOGLE_FACT_CHECK_TOOL_NAME = "google_fact_check_search"

GOOGLE_FACT_CHECK_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": GOOGLE_FACT_CHECK_TOOL_NAME,
        "description": (
            "Consulta la API de Google Fact Check Tools para comprobar la veracidad "
            "de una afirmación o noticia mediante verificadores independientes y obtener "
            "sus valoraciones, resúmenes y enlaces oficiales."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": (
                        "Consulta concisa con la afirmación principal o tema de la noticia "
                        "a verificar (máximo 200 caracteres)."
                    ),
                },
                "language_code": {
                    "type": "string",
                    "description": "Código de idioma ISO-639-1 opcional (por ejemplo, 'es').",
                },
            },
            "required": ["query"],
        },
    },
}


@dataclass(frozen=True, slots=True)
class FactCheckToolExecution:
    """Result of executing the Google Fact Check LLM tool."""

    status: str
    query_used: str
    claims: list[FactCheckClaim]
    payload: dict[str, Any]
    error: str | None = None


class GoogleFactCheckTool:
    """Callable tool exposing Google Fact Check search to an LLM agent loop."""

    name: str = GOOGLE_FACT_CHECK_TOOL_NAME
    schema: dict[str, Any] = GOOGLE_FACT_CHECK_TOOL_SCHEMA

    def __init__(
        self,
        *,
        config: FactCheckConfig,
        client: GoogleFactCheckClient | None = None,
    ) -> None:
        self.config = config
        self.client = client or GoogleFactCheckClient(config)

    @property
    def is_configured(self) -> bool:
        return bool(self.config.api_key)

    def execute(
        self,
        query: str,
        *,
        language_code: str | None = None,
    ) -> FactCheckToolExecution:
        """Invoke Google Fact Check API and return both typed claims and JSON payload."""
        compacted = _compact_fact_check_query(query)
        if not self.is_configured:
            return FactCheckToolExecution(
                status="not_configured",
                query_used=compacted,
                claims=[],
                payload={
                    "status": "not_configured",
                    "query_used": compacted,
                    "claims": [],
                    "detail": "GOOGLE_FACT_CHECK_API_KEY no está configurada.",
                },
                error="GOOGLE_FACT_CHECK_API_KEY is not configured",
            )

        try:
            if language_code and language_code.strip() and language_code.strip() != self.config.language_code:
                temp_cfg = replace(self.config, language_code=language_code.strip())
                client = GoogleFactCheckClient(temp_cfg, session=self.client.session)
                claims = client.search_claims(compacted)
            else:
                claims = self.client.search_claims(compacted)
        except Exception as exc:
            return FactCheckToolExecution(
                status="error",
                query_used=compacted,
                claims=[],
                payload={
                    "status": "error",
                    "query_used": compacted,
                    "claims": [],
                    "detail": str(exc),
                },
                error=str(exc),
            )

        serialized_claims = [claim.model_dump(mode="json") for claim in claims]
        status = "checked" if claims else "no_claims_found"
        return FactCheckToolExecution(
            status=status,
            query_used=compacted,
            claims=claims,
            payload={
                "status": status,
                "query_used": compacted,
                "claims_count": len(claims),
                "claims": serialized_claims,
            },
        )
