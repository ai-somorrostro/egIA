"""End-to-end query orchestration connecting embeddings, ES, LLM, Fact Check, and Postgres."""

from __future__ import annotations

from collections import defaultdict
import time

from api.schemas import (
    FactCheckSummary,
    MediaOutletSummary,
    QueryRequest,
    QueryResponse,
    SourceArticle,
)
from api.services.explainability import (
    build_explainability_summary,
    build_retrieval_trace,
    is_abstention_answer,
)
from api.services.fact_check import FactCheckService
from api.services.retrieval import SemanticRetriever
from api.services.synthesis import ABSTENTION_TEXT, NewsConsensusSynthesizer, build_consensus_messages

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
    if fact_check.consensus_truth_percentage is not None:
        parts.append(
            f"Veracidad del consenso: {fact_check.consensus_truth_percentage:.1f}%."
        )
    if fact_check.overall_verdict:
        parts.append(f"Veredicto agregado: {fact_check.overall_verdict}.")
    if fact_check.reality_summary:
        parts.append(f"Resumen de la noticia real: {fact_check.reality_summary}")
    if fact_check.fact_check_links:
        first_link = fact_check.fact_check_links[0]
        parts.append(f"Enlace de fact check: {first_link.url}")
    if fact_check.most_accurate_media is not None:
        best = fact_check.most_accurate_media
        pct = (
            best.alignment_percentage
            if best.alignment_percentage is not None
            else round(best.reality_score * 100.0, 1)
        )
        parts.append(
            f"Medio que más se acerca a la realidad: {best.media_display_name} "
            f"({pct:.1f}%; {best.reason})"
        )
    elif fact_check.claims:
        first_claim = fact_check.claims[0]
        if first_claim.reviews:
            rev = first_claim.reviews[0]
            rating = rev.textual_rating or rev.verdict
            pub = rev.publisher_name or "verificador externo"
            parts.append(f"Referencia principal: {pub} califica la afirmación como «{rating}».")
    return " ".join(parts)


def _summarize_media_outlets(sources: list[SourceArticle]) -> list[MediaOutletSummary]:
    grouped: dict[str, list[SourceArticle]] = defaultdict(list)
    for src in sources:
        if src.media:
            grouped[src.media].append(src)

    outlets: list[MediaOutletSummary] = []
    for media_slug, items in grouped.items():
        max_score = max(max(-1.0, min(1.0, item.score)) for item in items)
        outlets.append(
            MediaOutletSummary(
                media=media_slug,
                media_display_name=items[0].media_display_name,
                articles_count=len(items),
                max_similarity_pct=round(((1.0 + max_score) / 2.0) * 100.0, 1),
                article_urls=[item.url for item in items if item.url],
            )
        )
    outlets.sort(key=lambda item: (-item.max_similarity_pct, -item.articles_count, item.media))
    return outlets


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
        raw_threshold = getattr(retrieval, "similarity_threshold", None)
        threshold_used = (
            float(raw_threshold)
            if isinstance(raw_threshold, (int, float))
            else (
                request.similarity_threshold
                if request.similarity_threshold is not None
                else 0.40
            )
        )
        threshold_pct = round(((1.0 + max(-1.0, min(1.0, threshold_used))) / 2.0) * 100.0, 1)

        abstained = False
        abstention_reason: str | None = None
        prompt_messages: list[dict[str, str]] | None = None

        if found:
            best_score = max(float(s.score) for s in sources)
            if best_score < threshold_used:
                abstained = True
                abstention_reason = "below_similarity_threshold"
                consensus_summary = ABSTENTION_TEXT
                synthesis_mode = "abstained"
            else:
                t1 = time.perf_counter()
                synthesis = self.synthesizer.synthesize(request.question, sources)
                timings["synthesis_ms"] = int((time.perf_counter() - t1) * 1000)
                consensus_summary = synthesis.answer
                synthesis_mode = synthesis.mode
                prompt_messages = getattr(synthesis, "messages", None)
                if not prompt_messages:
                    prompt_messages = build_consensus_messages(request.question, sources)
                if is_abstention_answer(consensus_summary):
                    abstained = True
                    abstention_reason = "insufficient_context"
        else:
            abstained = True
            abstention_reason = "no_matching_articles"
            consensus_summary = NO_RESULTS_MESSAGE
            synthesis_mode = "no_results"

        if request.include_fact_check:
            t2 = time.perf_counter()
            fact_check = self.fact_checker.check_and_rank(
                request.question,
                sources,
                consensus_summary=consensus_summary if (found and not abstained) else None,
            )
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
        media_outlets = _summarize_media_outlets(sources)
        media_count = len(media_outlets)

        explainability = build_explainability_summary(
            request.question,
            consensus_summary,
            sources,
            abstained=abstained,
            abstention_reason=abstention_reason,
            threshold_used=threshold_used,
        )
        retrieval_trace = build_retrieval_trace(
            question=request.question,
            retrieval=retrieval,
            sources=sources,
            threshold_used=threshold_used,
            abstained=abstained,
            synthesis_mode=synthesis_mode,
            include_prompt=request.include_trace,
            prompt_messages=prompt_messages,
        )

        return QueryResponse(
            question=request.question,
            found=found,
            abstained=abstained,
            abstention_reason=abstention_reason,
            answer="\n\n".join(sections),
            consensus_summary=consensus_summary,
            synthesis_mode=synthesis_mode,
            similarity_threshold_used=threshold_used,
            similarity_threshold_pct=threshold_pct,
            media_count=media_count,
            media_outlets=media_outlets,
            sources=sources,
            fact_check=fact_check,
            explainability=explainability,
            retrieval_trace=retrieval_trace,
            timings_ms=timings,
        )
