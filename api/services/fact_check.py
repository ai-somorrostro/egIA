"""Google Fact Check Tools API client, outlet reality comparison, and Postgres persistence."""

from __future__ import annotations

import logging
import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Sequence
from typing import Any, Literal

import requests

from api.config import FactCheckConfig
from api.schemas import (
    FactCheckClaim,
    FactCheckLink,
    FactCheckReview,
    FactCheckSummary,
    MediaRealityScore,
    SourceArticle,
)
from rag.embeddings import VLLMEmbeddingClient
from storage.postgres.db import PostgresConfig, get_connection
from storage.postgres.queries import save_fact_check

logger = logging.getLogger("egia.api.fact_check")

VerdictLiteral = Literal[
    "true", "mostly_true", "mixed", "mostly_false", "false", "unverified"
]

_DEBUNK_RE = re.compile(
    r"\b(?:falso|falsa|bulo|bulos|engañoso|engañosa|desmiente|desmentido|desmentida|"
    r"mentira|manipulado|manipulada|no es cierto|sin pruebas|carece de fundamento|"
    r"desinformaci[oó]n|fake)\b",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[a-z0-9áéíóúüñ]{3,}", re.IGNORECASE)
_CLAIM_STOPWORDS: frozenset[str] = frozenset(
    {
        "cierto", "verdad", "falso", "falsa", "bulo", "bulos", "mentira", "sobre",
        "entre", "desde", "hasta", "para", "como", "cuando", "donde", "quien",
        "cual", "todos", "todas", "este", "esta", "estos", "estas", "haber",
        "habido", "tiene", "tienen", "sido", "esta", "estan", "espan", "espana",
    }
)

# Ordered from most specific to generic so partial/mostly ratings match before true/false.
_RATING_RULES: tuple[tuple[tuple[str, ...], VerdictLiteral, float], ...] = (
    (
        (
            "mostly false",
            "mayormente falso",
            "mayormente falsa",
            "parcialmente falso",
            "parcialmente falsa",
            "casi falso",
            "enganoso",
            "engañosa",
            "misleading",
            "out of context",
            "fuera de contexto",
            "exagerado",
            "altered",
            "manipulado",
        ),
        "mostly_false",
        0.25,
    ),
    (
        (
            "mostly true",
            "mayormente cierto",
            "mayormente verdadero",
            "parcialmente cierto",
            "parcialmente verdadero",
            "casi cierto",
            "casi verdadero",
            "needs context",
            "necesita contexto",
        ),
        "mostly_true",
        0.75,
    ),
    (
        (
            "half true",
            "media verdad",
            "mixed",
            "mixto",
            "a medias",
            "impreciso",
            "inexacto",
            "contradictorio",
            "partly",
        ),
        "mixed",
        0.5,
    ),
    (
        (
            "pants on fire",
            "false",
            "falso",
            "falsa",
            "bulo",
            "mentira",
            "fake",
            "incorrecto",
            "incorrect",
            "fabricated",
            "inventado",
        ),
        "false",
        0.0,
    ),
    (
        (
            "true",
            "verdadero",
            "verdadera",
            "cierto",
            "cierta",
            "correcto",
            "correct",
            "verificado",
            "accurate",
            "confirmed",
        ),
        "true",
        1.0,
    ),
)


def _strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def normalize_textual_rating(
    rating: str | None,
) -> tuple[VerdictLiteral, float | None]:
    """Map heterogeneous fact-checker ratings to egIA verdict + numeric truth score."""
    if not rating or not rating.strip():
        return "unverified", None

    cleaned = _strip_accents(rating.lower()).strip()
    for markers, verdict, score in _RATING_RULES:
        if any(_strip_accents(marker) in cleaned for marker in markers):
            return verdict, score
    return "unverified", None


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    norm_l = math.sqrt(sum(a * a for a in left))
    norm_r = math.sqrt(sum(b * b for b in right))
    if norm_l <= 0.0 or norm_r <= 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_l * norm_r)))


def _jaccard_overlap(text_a: str, text_b: str) -> float:
    tokens_a = {t.lower() for t in _TOKEN_RE.findall(text_a)}
    tokens_b = {t.lower() for t in _TOKEN_RE.findall(text_b)}
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


def _score_to_label(
    score: float, *, has_conclusive_claims: bool
) -> Literal["muy_cercano", "cercano", "parcial", "alejado", "indeterminado"]:
    if not has_conclusive_claims:
        return "indeterminado"
    if score >= 0.75:
        return "muy_cercano"
    if score >= 0.55:
        return "cercano"
    if score >= 0.35:
        return "parcial"
    return "alejado"


def _verdict_from_score(score: float | None) -> VerdictLiteral:
    if score is None:
        return "unverified"
    if score >= 0.85:
        return "true"
    if score >= 0.65:
        return "mostly_true"
    if score >= 0.40:
        return "mixed"
    if score >= 0.15:
        return "mostly_false"
    return "false"


def _compact_fact_check_query(question: str) -> str:
    cleaned = re.sub(r"\s+", " ", question).strip()
    if len(cleaned) <= 200:
        return cleaned
    return cleaned[:197].rsplit(" ", 1)[0]


class GoogleFactCheckClient:
    """HTTP client for Google Fact Check Tools API ``claims:search``."""

    def __init__(
        self,
        config: FactCheckConfig,
        session: requests.Session | None = None,
    ) -> None:
        self.config = config
        self.session = session or requests.Session()

    def search_claims(self, query: str) -> list[FactCheckClaim]:
        if not self.config.api_key:
            raise ValueError("GOOGLE_FACT_CHECK_API_KEY is not configured")

        endpoint = f"{self.config.base_url}/claims:search"
        params: dict[str, Any] = {
            "query": _compact_fact_check_query(query),
            "pageSize": self.config.page_size,
            "key": self.config.api_key,
        }
        if self.config.language_code:
            params["languageCode"] = self.config.language_code

        resp = self.session.get(
            endpoint,
            params=params,
            timeout=self.config.timeout_seconds,
        )
        resp.raise_for_status()
        payload = resp.json()

        claims: list[FactCheckClaim] = []
        for raw_claim in payload.get("claims", []):
            claim_text = str(raw_claim.get("text") or "").strip()
            if not claim_text:
                continue
            reviews: list[FactCheckReview] = []
            for raw_rev in raw_claim.get("claimReview", []):
                publisher = raw_rev.get("publisher") or {}
                textual_rating = raw_rev.get("textualRating")
                verdict, truth_score = normalize_textual_rating(textual_rating)
                reviews.append(
                    FactCheckReview(
                        publisher_name=publisher.get("name"),
                        publisher_site=publisher.get("site"),
                        url=raw_rev.get("url"),
                        title=raw_rev.get("title"),
                        review_date=raw_rev.get("reviewDate"),
                        textual_rating=textual_rating,
                        verdict=verdict,
                        truth_score=truth_score,
                        language_code=raw_rev.get("languageCode"),
                    )
                )
            claims.append(
                FactCheckClaim(
                    text=claim_text,
                    claimant=raw_claim.get("claimant"),
                    claim_date=raw_claim.get("claimDate"),
                    reviews=reviews,
                )
            )
        return claims


class FactCheckService:
    """Queries Google Fact Check, scores retrieved media against reality, and persists verdicts."""

    def __init__(
        self,
        *,
        config: FactCheckConfig,
        client: GoogleFactCheckClient | None = None,
        embedding_client: VLLMEmbeddingClient | None = None,
        chat_client: Any = None,
        pg_config: PostgresConfig | None = None,
        pg_connection_factory: Callable[[PostgresConfig], Any] = get_connection,
    ) -> None:
        self.config = config
        self.client = client or GoogleFactCheckClient(config)
        self.embedding_client = embedding_client
        self.chat_client = chat_client
        self.pg_config = pg_config
        self.pg_connection_factory = pg_connection_factory

    def _compute_media_similarities(
        self,
        media_texts: dict[str, str],
        claim_texts: list[str],
    ) -> dict[str, list[float]]:
        media_keys = list(media_texts.keys())
        if not media_keys or not claim_texts:
            return {}

        if self.embedding_client is not None:
            try:
                all_texts = [media_texts[k] for k in media_keys] + claim_texts
                vectors = self.embedding_client.embed_texts(all_texts, role="passage")
                if len(vectors) == len(all_texts):
                    media_vecs = vectors[: len(media_keys)]
                    claim_vecs = vectors[len(media_keys) :]
                    return {
                        media_keys[i]: [
                            max(0.0, _cosine(media_vecs[i], c_vec))
                            for c_vec in claim_vecs
                        ]
                        for i in range(len(media_keys))
                    }
            except Exception as exc:
                logger.warning(
                    "Falling back to lexical similarity in fact-check comparison: %s",
                    exc,
                )

        return {
            key: [_jaccard_overlap(media_texts[key], c_text) for c_text in claim_texts]
            for key in media_keys
        }

    def _filter_and_rank_claims(
        self,
        question: str,
        claims: list[FactCheckClaim],
    ) -> list[FactCheckClaim]:
        """Keep only Google Fact Check claims semantically/lexically relevant to ``question``."""
        if not claims:
            return []

        claim_texts = [
            " ".join([c.text] + [r.title for r in c.reviews if r.title]).strip()
            for c in claims
        ]
        q_tokens = [
            _strip_accents(t.lower())
            for t in _TOKEN_RE.findall(question)
            if len(t) >= 4 and _strip_accents(t.lower()) not in _CLAIM_STOPWORDS
        ]
        q_stems = list(dict.fromkeys(t[:5] if len(t) >= 5 else t for t in q_tokens))

        def _stem_overlap(text: str) -> float:
            if not q_stems:
                return 0.0
            words = re.findall(r"[a-z0-9]+", _strip_accents(text.lower()))
            hits = sum(
                1 for stem in q_stems if any(w.startswith(stem[:4]) for w in words)
            )
            return hits / len(q_stems)

        sem_scores: list[float] | None = None
        if self.embedding_client is not None:
            try:
                q_vecs = self.embedding_client.embed_texts([question], role="query")
                c_vecs = self.embedding_client.embed_texts(claim_texts, role="passage")
                if len(q_vecs) == 1 and len(c_vecs) == len(claim_texts):
                    sem_scores = [max(0.0, _cosine(q_vecs[0], c_vec)) for c_vec in c_vecs]
            except Exception as exc:
                logger.warning("Falling back to lexical claim filtering: %s", exc)

        scored: list[tuple[float, float, int, FactCheckClaim]] = []
        for idx, claim in enumerate(claims):
            lex = _stem_overlap(claim_texts[idx])
            if sem_scores is not None:
                sem = sem_scores[idx]
                if sem < 0.38:
                    continue
                combined = sem + 0.15 * lex
                scored.append((combined, sem, idx, claim))
            else:
                if q_stems and lex == 0.0 and _jaccard_overlap(question, claim_texts[idx]) < 0.08:
                    continue
                scored.append((lex, lex, idx, claim))

        if not scored:
            return []

        scored.sort(key=lambda item: (-item[0], item[2]))
        best_combined = scored[0][0]
        if sem_scores is not None and best_combined >= 0.44:
            scored = [item for item in scored if item[0] >= best_combined - 0.14]

        return [item[3] for item in scored]

    def _rank_media_against_claims(
        self,
        sources: list[SourceArticle],
        claims: list[FactCheckClaim],
    ) -> tuple[MediaRealityScore | None, list[MediaRealityScore], str | None]:
        if not sources:
            return None, [], None

        grouped: dict[str, list[SourceArticle]] = defaultdict(list)
        for src in sources:
            grouped[src.media].append(src)

        scored_claims: list[tuple[FactCheckClaim, float, str]] = []
        all_truth_scores: list[float] = []
        for claim in claims:
            review_scores = [
                r.truth_score for r in claim.reviews if r.truth_score is not None
            ]
            if not review_scores:
                continue
            avg_truth = sum(review_scores) / len(review_scores)
            all_truth_scores.extend(review_scores)
            publishers = ", ".join(
                dict.fromkeys(
                    r.publisher_name for r in claim.reviews if r.publisher_name
                )
            )
            scored_claims.append((claim, avg_truth, publishers))

        overall_verdict = (
            _verdict_from_score(sum(all_truth_scores) / len(all_truth_scores))
            if all_truth_scores
            else None
        )
        if not scored_claims:
            return None, [], overall_verdict

        media_texts: dict[str, str] = {}
        for media_slug, items in grouped.items():
            combined = " ".join(
                f"{item.title} {item.snippet}" for item in items
            ).strip()
            media_texts[media_slug] = combined[:4000]

        claim_texts = [
            " ".join(
                [claim.text]
                + [r.title for r in claim.reviews if r.title]
            ).strip()
            for claim, _, _ in scored_claims
        ]
        sim_matrix = self._compute_media_similarities(media_texts, claim_texts)

        ranking: list[MediaRealityScore] = []
        for media_slug, items in grouped.items():
            display_name = items[0].media_display_name
            text_blob = media_texts[media_slug]
            has_debunk = bool(_DEBUNK_RE.search(text_blob))
            sims = sim_matrix.get(media_slug, [0.0] * len(scored_claims))

            weighted_scores: list[tuple[float, float]] = []
            best_claim_note = ""
            best_weight = -1.0

            for idx, (claim, truth_score, publishers) in enumerate(scored_claims):
                sim = sims[idx] if idx < len(sims) else 0.0
                weight = max(0.15, sim)
                if truth_score >= 0.65:
                    # Verified true claim: closer semantic alignment implies closer to reality.
                    alignment = 0.45 + 0.55 * min(1.0, sim * 1.15) * truth_score
                    note = "coincide con afirmación verificada como cierta"
                elif truth_score <= 0.35:
                    # Verified false claim: debunking aligns with reality; echoing without warning lowers score.
                    if has_debunk:
                        alignment = 0.65 + 0.35 * min(1.0, sim * 1.15)
                        note = "recoge matices o desmentido frente a una afirmación falsa"
                    elif sim >= 0.35:
                        alignment = max(0.05, 0.45 - 0.35 * sim)
                        note = "reproduce contenido cercano a una afirmación desmentida sin refutarla"
                    else:
                        alignment = 0.55
                        note = "no reproduce la afirmación desmentida"
                else:
                    alignment = 0.45 + 0.25 * sim
                    note = "cubre una cuestión con verificación mixta"

                weighted_scores.append((alignment, weight))
                if weight > best_weight:
                    best_weight = weight
                    pub_info = f" ({publishers})" if publishers else ""
                    best_claim_note = f"{note}{pub_info}"

            total_weight = sum(w for _, w in weighted_scores) or 1.0
            final_score = round(
                max(
                    0.0,
                    min(1.0, sum(a * w for a, w in weighted_scores) / total_weight),
                ),
                3,
            )
            ranking.append(
                MediaRealityScore(
                    media=media_slug,
                    media_display_name=display_name,
                    reality_score=final_score,
                    alignment_percentage=round(final_score * 100.0, 1),
                    alignment_label=_score_to_label(
                        final_score, has_conclusive_claims=True
                    ),
                    supporting_articles=len(items),
                    reason=(
                        f"{display_name} ({round(final_score * 100.0, 1):.1f}%): {best_claim_note}."
                    ),
                    article_urls=[item.url for item in items if item.url],
                )
            )

        ranking.sort(
            key=lambda item: (-item.reality_score, -item.supporting_articles, item.media)
        )
        return ranking[0], ranking, overall_verdict

    @staticmethod
    def _extract_fact_check_links(claims: list[FactCheckClaim]) -> list[FactCheckLink]:
        links: list[FactCheckLink] = []
        seen_urls: set[str] = set()
        for claim in claims:
            for rev in claim.reviews:
                if not rev.url or rev.url in seen_urls:
                    continue
                seen_urls.add(rev.url)
                links.append(
                    FactCheckLink(
                        title=rev.title or claim.text,
                        url=rev.url,
                        publisher_name=rev.publisher_name or rev.publisher_site,
                        textual_rating=rev.textual_rating,
                        verdict=rev.verdict,
                        review_date=rev.review_date,
                    )
                )
        return links

    @staticmethod
    def _build_fallback_reality_summary(claims: list[FactCheckClaim]) -> str | None:
        if not claims:
            return None
        parts: list[str] = []
        for claim in claims[:2]:
            if claim.reviews:
                rev = claim.reviews[0]
                pub = rev.publisher_name or rev.publisher_site or "Verificador externo"
                rating = rev.textual_rating or rev.verdict
                title_part = f" («{rev.title}»)" if rev.title else ""
                parts.append(
                    f"Sobre «{claim.text}», {pub} concluye que es «{rating}»{title_part}."
                )
            else:
                parts.append(f"Afirmación registrada: «{claim.text}».")
        return " ".join(parts)

    def _deterministic_consensus_comparison(
        self,
        *,
        consensus_summary: str | None,
        claims: list[FactCheckClaim],
        ranking: list[MediaRealityScore],
    ) -> tuple[float | None, str | None]:
        scored_claims: list[tuple[FactCheckClaim, float]] = []
        for claim in claims:
            scores = [r.truth_score for r in claim.reviews if r.truth_score is not None]
            if scores:
                scored_claims.append((claim, sum(scores) / len(scores)))
        if not scored_claims:
            return None, None

        if not consensus_summary or not consensus_summary.strip():
            if ranking:
                avg_score = sum(item.reality_score for item in ranking) / len(ranking)
                pct = round(max(0.0, min(1.0, avg_score)) * 100.0, 1)
                return pct, "Estimación calculada a partir del alineamiento medio de los medios con Google Fact Check."
            avg_truth = sum(score for _, score in scored_claims) / len(scored_claims)
            return round(avg_truth * 100.0, 1), "Basado en el promedio de calificaciones de Google Fact Check."

        claim_texts = [
            " ".join([claim.text] + [r.title for r in claim.reviews if r.title]).strip()
            for claim, _ in scored_claims
        ]
        sim_matrix = self._compute_media_similarities(
            {"consensus": consensus_summary[:4000]},
            claim_texts,
        )
        sims = sim_matrix.get("consensus", [0.0] * len(scored_claims))
        has_debunk = bool(_DEBUNK_RE.search(consensus_summary))

        weighted: list[tuple[float, float]] = []
        explanation = ""
        best_weight = -1.0
        for idx, (_, truth_score) in enumerate(scored_claims):
            sim = sims[idx] if idx < len(sims) else 0.0
            weight = max(0.15, sim)
            if truth_score >= 0.65:
                alignment = 0.45 + 0.55 * min(1.0, sim * 1.15) * truth_score
                note = "El consenso de los medios coincide con hechos verificados como ciertos."
            elif truth_score <= 0.35:
                if has_debunk:
                    alignment = 0.65 + 0.35 * min(1.0, sim * 1.15)
                    note = "El consenso recoge el desmentido frente a la afirmación falsa verificada."
                elif sim >= 0.35:
                    alignment = max(0.05, 0.45 - 0.35 * sim)
                    note = "El consenso reproduce la afirmación desmentida sin reflejar su refutación."
                else:
                    alignment = 0.55
                    note = "El consenso no reproduce directamente la afirmación falsa detectada."
            else:
                alignment = 0.45 + 0.25 * sim
                note = "El consenso aborda una cuestión con verificación mixta o que requiere contexto."
            weighted.append((alignment, weight))
            if weight > best_weight:
                best_weight = weight
                explanation = note

        total_weight = sum(w for _, w in weighted) or 1.0
        final_score = max(0.0, min(1.0, sum(a * w for a, w in weighted) / total_weight))
        return round(final_score * 100.0, 1), explanation

    def _persist_fact_check(
        self,
        *,
        question: str,
        summary: FactCheckSummary,
        sources: list[SourceArticle],
    ) -> int | None:
        if not self.config.persist_to_postgres or self.pg_config is None:
            return None
        if not summary.claims:
            return None
        try:
            self.pg_config.connect_kwargs()
        except ValueError:
            return None

        target_article_id: str | None = None
        if summary.most_accurate_media is not None:
            for src in sources:
                if src.media == summary.most_accurate_media.media:
                    target_article_id = src.article_id
                    break
        if target_article_id is None and sources:
            target_article_id = sources[0].article_id

        verdict: VerdictLiteral = "unverified"
        if summary.overall_verdict in {
            "true",
            "mostly_true",
            "mixed",
            "mostly_false",
            "false",
            "unverified",
        }:
            verdict = summary.overall_verdict  # type: ignore[assignment]

        evidence_urls: list[str] = []
        for claim in summary.claims:
            for rev in claim.reviews:
                if rev.url and rev.url not in evidence_urls:
                    evidence_urls.append(rev.url)

        confidence = (
            summary.most_accurate_media.reality_score
            if summary.most_accurate_media is not None
            else None
        )
        explanation_parts = [summary.claims[0].text]
        if summary.most_accurate_media is not None:
            explanation_parts.append(summary.most_accurate_media.reason)

        try:
            with self.pg_connection_factory(self.pg_config) as conn:
                return save_fact_check(
                    conn,
                    article_id=target_article_id,
                    claim_text=question[:1000],
                    verdict=verdict,
                    confidence=confidence,
                    source_api="google_fact_check_tools",
                    explanation=" | ".join(explanation_parts),
                    evidence_urls=evidence_urls,
                )
        except Exception as exc:
            logger.warning("Could not persist Google Fact Check result to PostgreSQL: %s", exc)
            return None

    def check_and_rank(
        self,
        question: str,
        sources: list[SourceArticle],
        *,
        consensus_summary: str | None = None,
    ) -> FactCheckSummary:
        """Query Google Fact Check API (via LLM tool when available) and rank media against reality."""
        if not self.config.api_key:
            return FactCheckSummary(
                status="not_configured",
                query_used=_compact_fact_check_query(question),
                detail=(
                    "GOOGLE_FACT_CHECK_API_KEY no está configurada; no se pudo "
                    "contrastar con la API de Google Fact Check."
                ),
            )

        query_used = _compact_fact_check_query(question)
        tool_called = False
        tool_query: str | None = None
        llm_truth_pct: float | None = None
        llm_reality_summary: str | None = None
        llm_comparison: str | None = None

        if self.chat_client is not None and consensus_summary:
            from agent.loop import FactCheckAgentLoop
            from agent.tools.google_fact_check import GoogleFactCheckTool

            fc_tool = GoogleFactCheckTool(config=self.config, client=self.client)
            agent_loop = FactCheckAgentLoop(
                fact_check_tool=fc_tool,
                chat_client=self.chat_client,
                claim_filter=self._filter_and_rank_claims,
            )
            agent_result = agent_loop.run(
                question=question,
                consensus_summary=consensus_summary,
                fallback_query=query_used,
            )
            execution = agent_result.execution
            tool_called = agent_result.tool_called
            tool_query = execution.query_used
            query_used = execution.query_used
            if execution.status == "error":
                return FactCheckSummary(
                    status="error",
                    query_used=query_used,
                    tool_called=tool_called,
                    tool_query=tool_query,
                    detail=f"Error al consultar Google Fact Check API: {execution.error}",
                )
            claims = execution.claims
            llm_truth_pct = agent_result.consensus_truth_percentage
            llm_reality_summary = agent_result.reality_summary
            llm_comparison = agent_result.comparison_explanation
        else:
            try:
                claims = self._filter_and_rank_claims(
                    question,
                    self.client.search_claims(query_used),
                )
                tool_called = True
                tool_query = query_used
            except Exception as exc:
                logger.warning("Google Fact Check API request failed: %s", exc)
                return FactCheckSummary(
                    status="error",
                    query_used=query_used,
                    detail=f"Error al consultar Google Fact Check API: {exc}",
                )

        if not claims:
            return FactCheckSummary(
                status="no_claims_found",
                query_used=query_used,
                tool_called=tool_called,
                tool_query=tool_query,
                detail="Google Fact Check no devolvió verificaciones publicadas para esta consulta.",
            )

        most_accurate, ranking, overall_verdict = self._rank_media_against_claims(
            sources, claims
        )
        fact_check_links = self._extract_fact_check_links(claims)
        fallback_pct, fallback_comp = self._deterministic_consensus_comparison(
            consensus_summary=consensus_summary,
            claims=claims,
            ranking=ranking,
        )
        consensus_truth_pct = (
            (llm_truth_pct if llm_truth_pct is not None else fallback_pct)
            if overall_verdict is not None
            else None
        )
        reality_summary = llm_reality_summary or self._build_fallback_reality_summary(claims)
        comparison_explanation = llm_comparison or fallback_comp

        summary = FactCheckSummary(
            status="checked",
            query_used=query_used,
            overall_verdict=overall_verdict,
            consensus_truth_percentage=consensus_truth_pct,
            reality_summary=reality_summary,
            comparison_explanation=comparison_explanation,
            fact_check_links=fact_check_links,
            tool_called=tool_called,
            tool_query=tool_query,
            claims=claims,
            most_accurate_media=most_accurate,
            media_ranking=ranking,
        )
        persisted_id = self._persist_fact_check(
            question=question,
            summary=summary,
            sources=sources,
        )
        if persisted_id is not None:
            summary = summary.model_copy(update={"persisted_fact_check_id": persisted_id})
        return summary
