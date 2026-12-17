"""Explainability, citation-to-claim support metrics, abstention detection, and RAG trace."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from api.schemas import (
    ClaimSupportItem,
    ExplainabilitySummary,
    RetrievalTrace,
    RetrievalTraceFragment,
    SourceArticle,
)

_CITATION_RE = re.compile(r"\[?(P\d+)\]?")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD_RE = re.compile(r"[a-z0-9áéíóúüñ]{3,}", re.IGNORECASE)

_ABSTENTION_MARKERS: tuple[str, ...] = (
    "no tengo información suficiente",
    "no hay información suficiente",
    "no dispongo de información suficiente",
    "no he encontrado ninguna noticia relacionada",
    "los pasajes proporcionados no contienen información",
    "no se menciona en las noticias recopiladas",
)

_STOPWORDS: frozenset[str] = frozenset(
    {
        "que", "los", "las", "una", "uno", "unos", "unas", "por", "para", "con", "sin",
        "sobre", "entre", "desde", "hasta", "como", "cuando", "donde", "quien", "cual",
        "cuales", "esta", "este", "estos", "estas", "ese", "esa", "esos", "esas", "pero",
        "mas", "muy", "tambien", "segun", "entre", "ante", "bajo", "tras", "durante",
        "medios", "medio", "noticia", "noticias", "periodico", "periodicos", "articulo",
        "articulos", "fuente", "fuentes", "respuesta", "pregunta", "cierto", "verdad",
    }
)


def _strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _content_stems(text: str) -> set[str]:
    stems: set[str] = set()
    for token in _WORD_RE.findall(_strip_accents(text.lower())):
        if token in _STOPWORDS:
            continue
        stems.add(token[:5] if len(token) >= 5 else token)
    return stems


def is_abstention_answer(answer: str | None) -> bool:
    """Return True if the generated answer explicitly abstains due to insufficient evidence."""
    if not answer or not answer.strip():
        return True
    lowered = _strip_accents(answer.lower())
    return any(_strip_accents(marker) in lowered for marker in _ABSTENTION_MARKERS)


def compute_matched_terms(question: str, title: str, chunk_texts: list[str]) -> list[str]:
    """Return unique query content words/stems present in the article title or retrieved chunks."""
    q_tokens: list[str] = []
    seen: set[str] = set()
    for raw_tok in _WORD_RE.findall(_strip_accents(question.lower())):
        if raw_tok in _STOPWORDS:
            continue
        if raw_tok not in seen:
            seen.add(raw_tok)
            q_tokens.append(raw_tok)

    haystack_words = re.findall(
        r"[a-z0-9]+",
        _strip_accents(f"{title} {' '.join(chunk_texts)}".lower()),
    )
    matched: list[str] = []
    for tok in q_tokens:
        stem = tok[:5] if len(tok) >= 5 else tok
        if any(hw.startswith(stem[:4]) for hw in haystack_words):
            matched.append(tok)
    return matched


def _split_claims(consensus_summary: str) -> list[str]:
    claims: list[str] = []
    for part in _SENTENCE_SPLIT_RE.split(consensus_summary.strip()):
        cleaned = re.sub(r"^[-*•\s]+", "", part).strip()
        if len(cleaned) >= 12:
            claims.append(cleaned)
    return claims


def extract_claim_supports(
    consensus_summary: str,
    sources: list[SourceArticle],
) -> list[ClaimSupportItem]:
    """Map each sentence/claim of ``consensus_summary`` to cited ``[P*]`` sources and measure support."""
    if not consensus_summary.strip() or not sources:
        return []

    by_id: dict[str, SourceArticle] = {src.citation_id: src for src in sources}
    source_stems: dict[str, set[str]] = {
        src.citation_id: _content_stems(
            f"{src.title} {src.snippet} " + " ".join(c.chunk_text for c in src.chunks)
        )
        for src in sources
    }

    supports: list[ClaimSupportItem] = []
    for claim in _split_claims(consensus_summary):
        cited = [
            cid
            for cid in dict.fromkeys(_CITATION_RE.findall(claim))
            if cid in by_id
        ]
        claim_without_cites = _CITATION_RE.sub("", claim)
        claim_stems = _content_stems(claim_without_cites)

        if cited:
            target_stems: set[str] = set()
            for cid in cited:
                target_stems.update(source_stems.get(cid, set()))
            max_sim = max(
                ((1.0 + max(-1.0, min(1.0, by_id[cid].score))) / 2.0)
                for cid in cited
            )
            overlap = (
                len(claim_stems & target_stems) / len(claim_stems)
                if claim_stems
                else 1.0
            )
            score = round(min(1.0, 0.6 * overlap + 0.4 * max_sim), 3)
            supported = overlap >= 0.20 or not claim_stems
        else:
            best_cid = ""
            best_overlap = 0.0
            for cid, stems in source_stems.items():
                ov = len(claim_stems & stems) / len(claim_stems) if claim_stems else 0.0
                if ov > best_overlap:
                    best_overlap = ov
                    best_cid = cid
            max_sim = (
                (1.0 + max(-1.0, min(1.0, by_id[best_cid].score))) / 2.0
                if best_cid
                else 0.0
            )
            score = round(min(1.0, 0.7 * best_overlap + 0.3 * max_sim), 3) if best_cid else 0.0
            supported = best_overlap >= 0.30

        supports.append(
            ClaimSupportItem(
                claim_text=claim,
                cited_ids=cited,
                support_score=score,
                supported=supported,
            )
        )
    return supports


def build_explainability_summary(
    question: str,
    consensus_summary: str,
    sources: list[SourceArticle],
    *,
    abstained: bool,
    abstention_reason: str | None,
    threshold_used: float,
) -> ExplainabilitySummary:
    """Compute fragment-level relevance and answer groundedness metrics."""
    threshold_pct = round(((1.0 + max(-1.0, min(1.0, threshold_used))) / 2.0) * 100.0, 1)

    if not sources:
        return ExplainabilitySummary(
            groundedness_score=0.0,
            citation_coverage_ratio=0.0,
            mean_source_similarity_pct=0.0,
            max_source_similarity_pct=0.0,
            lexical_overlap_ratio=0.0,
            relevance_metric_explanation=(
                f"Umbral calibrado en {threshold_pct:.1f}% de similitud ES (coseno ≥ {threshold_used:.2f}) "
                "combinado con filtro léxico de términos clave. Ningún fragmento superó los criterios de relevancia."
            ),
            claim_supports=[],
            limitations=[
                "Ningún artículo del índice superó el umbral mínimo de similitud y el filtro léxico.",
            ],
        )

    sim_pcts = [
        round(((1.0 + max(-1.0, min(1.0, src.score))) / 2.0) * 100.0, 1)
        for src in sources
    ]
    mean_sim = round(sum(sim_pcts) / len(sim_pcts), 1)
    max_sim = round(max(sim_pcts), 1)

    q_stems = _content_stems(question)
    corpus_stems: set[str] = set()
    for src in sources:
        corpus_stems.update(
            _content_stems(f"{src.title} {src.snippet} " + " ".join(c.chunk_text for c in src.chunks))
        )
    lexical_overlap = round(len(q_stems & corpus_stems) / len(q_stems), 3) if q_stems else 1.0

    claim_supports = [] if abstained else extract_claim_supports(consensus_summary, sources)
    if claim_supports:
        groundedness = round(
            sum(1 for c in claim_supports if c.supported) / len(claim_supports), 3
        )
        citation_cov = round(
            sum(1 for c in claim_supports if c.cited_ids) / len(claim_supports), 3
        )
    else:
        groundedness = 0.0
        citation_cov = 0.0

    limitations: list[str] = []
    if abstained:
        limitations.append(
            f"Abstención activada ({abstention_reason or 'evidencia insuficiente'}): "
            "el asistente evita afirmar hechos sin respaldo directo."
        )
    if lexical_overlap < 0.4 and q_stems:
        limitations.append(
            "Solapamiento léxico bajo (<40%): la similitud vectorial puede reflejar cercanía temática general más que respuesta directa."
        )
    unique_media = len({src.media for src in sources if src.media})
    if unique_media == 1:
        limitations.append(
            "Solo 1 medio aporta fragmentos relevantes; no hay contraste multi-fuente suficiente."
        )
    if claim_supports and citation_cov < 1.0:
        limitations.append(
            "Alguna oración de la respuesta carece de cita explícita [P*]; revisa los fragmentos de soporte."
        )

    return ExplainabilitySummary(
        groundedness_score=groundedness,
        citation_coverage_ratio=citation_cov,
        mean_source_similarity_pct=mean_sim,
        max_source_similarity_pct=max_sim,
        lexical_overlap_ratio=lexical_overlap,
        relevance_metric_explanation=(
            f"Recuperación calibrada con umbral ≥ {threshold_pct:.1f}% ES (coseno ≥ {threshold_used:.2f}) + "
            "guardia léxica anti-falsos positivos. Relevancia media de fragmentos: "
            f"{mean_sim:.1f}% (máx. {max_sim:.1f}%), solapamiento léxico {lexical_overlap * 100:.0f}% "
            f"y respaldo de afirmaciones (groundedness) {groundedness * 100:.0f}%."
        ),
        claim_supports=claim_supports,
        limitations=limitations,
    )


def build_retrieval_trace(
    *,
    question: str,
    retrieval: Any,
    sources: list[SourceArticle],
    threshold_used: float,
    abstained: bool,
    synthesis_mode: str,
    include_prompt: bool,
    prompt_messages: list[dict[str, str]] | None = None,
) -> RetrievalTrace:
    """Build a structured trace of the knowledge-base lookup and LLM prompt context."""
    threshold_pct = round(((1.0 + max(-1.0, min(1.0, threshold_used))) / 2.0) * 100.0, 1)
    fragments = [
        RetrievalTraceFragment(
            citation_id=src.citation_id,
            article_id=src.article_id,
            media=src.media_display_name or src.media,
            title=src.title,
            cosine_score=round(float(src.score), 4),
            similarity_pct=round(((1.0 + max(-1.0, min(1.0, src.score))) / 2.0) * 100.0, 1),
            matched_terms=list(getattr(src, "matched_terms", []) or []),
            chunk_id=src.chunks[0].chunk_id if src.chunks else f"{src.article_id}:0",
        )
        for src in sources
    ]

    prompt_preview: str | None = None
    if include_prompt and prompt_messages:
        rendered = "\n\n".join(
            f"[{m.get('role', 'user').upper()}]\n{m.get('content', '')}"
            for m in prompt_messages
        )
        prompt_preview = rendered[:4000] + ("…" if len(rendered) > 4000 else "")

    extracted_stems = list(getattr(retrieval, "extracted_stems", []) or [])
    if not extracted_stems:
        extracted_stems = sorted(_content_stems(question))

    filters_applied = dict(getattr(retrieval, "filters_applied", {}) or {})
    total_hits = int(getattr(retrieval, "total_hits", len(sources)) or 0)
    hits_above = int(getattr(retrieval, "hits_above_threshold", total_hits) or 0)
    hits_after_lex = int(getattr(retrieval, "hits_after_lexical_guard", len(sources)) or 0)

    return RetrievalTrace(
        query=question.strip(),
        extracted_stems=extracted_stems,
        embedding_model=str(getattr(retrieval, "embedding_model", "vLLM embeddings") or "vLLM embeddings"),
        embedding_dims=int(getattr(retrieval, "embedding_dims", 1024) or 1024),
        es_index=str(getattr(retrieval, "es_index", "egia-articles-chunks") or "egia-articles-chunks"),
        filters_applied=filters_applied,
        similarity_threshold_cosine=round(float(threshold_used), 4),
        similarity_threshold_pct=threshold_pct,
        es_total_hits=total_hits,
        hits_above_threshold=hits_above,
        hits_after_lexical_guard=hits_after_lex,
        selected_articles_count=len(sources),
        synthesis_mode=synthesis_mode,
        abstained=abstained,
        fragments=fragments,
        prompt_preview=prompt_preview,
    )
