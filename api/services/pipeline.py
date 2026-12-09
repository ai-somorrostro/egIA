"""End-to-end query orchestration connecting embeddings, ES, LLM, Fact Check, and Postgres."""

from __future__ import annotations

import time

from api.schemas import (
    FactCheckSummary,
    QueryRequest,
    QueryResponse,
    SourceArticle,
)
from api.services.fact_check import FactCheckService
from api.services.retrieval import SemanticRetriever
from api.services.synthesis import NewsConsensusSynthesizer

NO_RESULTS_MESSAGE = (
    "No he encontrado ninguna noticia relacionada, podrías indicarme la fuente."
)


def _format_sources_footer(sources: list[SourceArticle]) -> str:
    if not sources:
        return ""
    lines = ["Fuentes consultadas:"]
    for src in sources:
        authors = ", ".join(src.authors) if src.authors else "Autor no especificado"
        date_part = f" | Fecha: {src.published_at}" if src.published_at else ""
        lines.append(
            f"- [{src.citation_id}] {src.media_display_name} — {authors}{date_part} — "
            f"«{src.title}» ({src.url})"
        )
    return "\n".join(lines)


def _format_fact_check_section(fact_check: FactCheckSummary) -> str:
    if fact_check.status == "skipped":
        return ""
    if fact_check.status == "not_configured":
        return (
            "Verificación (Google Fact Check): No disponible porque falta configurar "
            "GOOGLE_FACT_CHECK_API_KEY."
        )
    if fact_check.status == "error":
        return f"Verificación (Google Fact Check): {fact_check.detail or 'Error de consulta.'}"
    if fact_check.status == "no_claims_found":
        return (
            "Verificación (Google Fact Check): No se encontraron verificaciones previas "
            "publicadas para esta consulta."
        )

    parts = [
        f"Verificación (Google Fact Check): Se encontraron {len(fact_check.claims)} "
        "afirmación(es) verificada(s)."
    ]
    if fact_check.overall_verdict:
        parts.append(f"Veredicto agregado: {fact_check.overall_verdict}.")
    if fact_check.most_accurate_media is not None:
        best = fact_check.most_accurate_media
        parts.append(
            f"Medio que más se acerca a la realidad: {best.media_display_name} "
            f"(puntuación {best.reality_score:.2f}/1.00; {best.reason})"
        )
    elif fact_check.claims:
        first_claim = fact_check.claims[0]
        if first_claim.reviews:
            rev = first_claim.reviews[0]
            rating = rev.textual_rating or rev.verdict
            pub = rev.publisher_name or "verificador externo"
            parts.append(f"Referencia principal: {pub} califica la afirmación como «{rating}».")
    return " ".join(parts)


class QueryPipelineService:
    """Coordinates semantic retrieval, consensus answer synthesis, and Google Fact Check."""

    def __init__(
        self,
        *,
        retriever: SemanticRetriever,
        synthesizer: NewsConsensusSynthesizer,
        fact_checker: FactCheckService,
    ) -> None:
        self.retriever = retriever
        self.synthesizer = synthesizer
        self.fact_checker = fact_checker

    def handle_query(self, request: QueryRequest) -> QueryResponse:
        total_start = time.perf_counter()
        timings: dict[str, int] = {}

        t0 = time.perf_counter()
        retrieval = self.retriever.retrieve(
            request.question,
            media=request.media,
            topic=request.topic,
            date_from=request.date_from,
            date_to=request.date_to,
            top_articles=request.top_articles,
            similarity_threshold=request.similarity_threshold,
        )
        timings["retrieval_ms"] = int((time.perf_counter() - t0) * 1000)

        sources = retrieval.articles
        found = len(sources) > 0

        if found:
            t1 = time.perf_counter()
            synthesis = self.synthesizer.synthesize(request.question, sources)
            timings["synthesis_ms"] = int((time.perf_counter() - t1) * 1000)
            consensus_summary = synthesis.answer
            synthesis_mode = synthesis.mode
        else:
            consensus_summary = NO_RESULTS_MESSAGE
            synthesis_mode = "no_results"

        if request.include_fact_check:
            t2 = time.perf_counter()
            fact_check = self.fact_checker.check_and_rank(request.question, sources)
            timings["fact_check_ms"] = int((time.perf_counter() - t2) * 1000)
        else:
            fact_check = FactCheckSummary(
                status="skipped",
                detail="Verificación desactivada en la petición.",
            )

        sections = [consensus_summary]
        fc_text = _format_fact_check_section(fact_check)
        if fc_text:
            sections.append(fc_text)
        sources_text = _format_sources_footer(sources)
        if sources_text:
            sections.append(sources_text)

        timings["total_ms"] = int((time.perf_counter() - total_start) * 1000)
        media_count = len({src.media for src in sources if src.media})

        return QueryResponse(
            question=request.question,
            found=found,
            answer="\n\n".join(sections),
            consensus_summary=consensus_summary,
            synthesis_mode=synthesis_mode,
            media_count=media_count,
            sources=sources,
            fact_check=fact_check,
            timings_ms=timings,
        )
