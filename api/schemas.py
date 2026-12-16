"""Pydantic v2 request and response contracts for the egIA FastAPI endpoints."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class QueryRequest(BaseModel):
    """Natural-language user question submitted from the web portal."""

    question: str = Field(
        ...,
        min_length=3,
        max_length=1000,
        description="Pregunta o afirmación que el usuario quiere consultar.",
    )
    media: list[str] | None = Field(
        default=None,
        description="Filtro opcional por slugs de medios (ej. ['elpais', 'rtve']).",
    )
    topic: str | None = Field(
        default=None,
        description="Filtro opcional por temática (ej. 'economia', 'politica_nacional').",
    )
    date_from: date | None = Field(
        default=None,
        description="Fecha mínima de publicación (YYYY-MM-DD).",
    )
    date_to: date | None = Field(
        default=None,
        description="Fecha máxima de publicación (YYYY-MM-DD).",
    )
    top_articles: int | None = Field(
        default=None,
        ge=1,
        le=200,
        description="Número máximo de artículos fuente a considerar.",
    )
    similarity_threshold: float | None = Field(
        default=None,
        ge=-1.0,
        le=1.0,
        description="Umbral mínimo de similitud coseno para aceptar noticias (0.40 = 70% ES).",
    )
    include_fact_check: bool = Field(
        default=True,
        description="Si es true, consulta la API de Google Fact Check y compara los medios.",
    )
    include_trace: bool = Field(
        default=False,
        description="Si es true, incluye en la traza el prompt completo enviado al modelo.",
    )


class SourceChunk(BaseModel):
    """Relevant fragment retrieved from Elasticsearch."""

    chunk_id: str
    chunk_index: int
    chunk_text: str
    score: float


class SourceArticle(BaseModel):
    """News source metadata used to build the answer and trace citations."""

    citation_id: str
    article_id: str
    media: str
    media_display_name: str
    authors: list[str] = Field(default_factory=list)
    title: str
    url: str
    published_at: str | None = None
    topic: str = ""
    section: str | None = None
    score: float
    similarity_percentage: float | None = Field(default=None, ge=0.0, le=100.0)
    matched_terms: list[str] = Field(default_factory=list)
    snippet: str
    chunks: list[SourceChunk] = Field(default_factory=list)

    @model_validator(mode="after")
    def _populate_similarity_percentage(self) -> SourceArticle:
        if self.similarity_percentage is None:
            clamped = max(-1.0, min(1.0, float(self.score)))
            self.similarity_percentage = round(((1.0 + clamped) / 2.0) * 100.0, 1)
        return self


class FactCheckReview(BaseModel):
    """Normalized ClaimReview entry returned by Google Fact Check Tools API."""

    publisher_name: str | None = None
    publisher_site: str | None = None
    url: str | None = None
    title: str | None = None
    review_date: str | None = None
    textual_rating: str | None = None
    verdict: Literal[
        "true", "mostly_true", "mixed", "mostly_false", "false", "unverified"
    ]
    truth_score: float | None = None
    language_code: str | None = None


class FactCheckClaim(BaseModel):
    """Verified claim returned by Google Fact Check Tools API."""

    text: str
    claimant: str | None = None
    claim_date: str | None = None
    reviews: list[FactCheckReview] = Field(default_factory=list)


class MediaOutletSummary(BaseModel):
    """Summary of a newspaper or digital media outlet covering the queried news."""

    media: str
    media_display_name: str
    articles_count: int = Field(..., ge=1)
    max_similarity_pct: float = Field(..., ge=0.0, le=100.0)
    article_urls: list[str] = Field(default_factory=list)


class FactCheckLink(BaseModel):
    """Direct link to a verified ClaimReview article returned by Google Fact Check."""

    title: str | None = None
    url: str
    publisher_name: str | None = None
    textual_rating: str | None = None
    verdict: Literal[
        "true", "mostly_true", "mixed", "mostly_false", "false", "unverified"
    ] = "unverified"
    review_date: str | None = None


class MediaRealityScore(BaseModel):
    """Estimated alignment of a news outlet against Google Fact Check findings."""

    media: str
    media_display_name: str
    reality_score: float = Field(..., ge=0.0, le=1.0)
    alignment_percentage: float | None = Field(default=None, ge=0.0, le=100.0)
    alignment_label: Literal[
        "muy_cercano", "cercano", "parcial", "alejado", "indeterminado"
    ]
    supporting_articles: int = Field(..., ge=1)
    reason: str
    article_urls: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _populate_alignment_percentage(self) -> MediaRealityScore:
        if self.alignment_percentage is None:
            clamped = max(0.0, min(1.0, float(self.reality_score)))
            self.alignment_percentage = round(clamped * 100.0, 1)
        return self


class FactCheckSummary(BaseModel):
    """Aggregated Google Fact Check result and media reality comparison."""

    status: Literal[
        "checked", "no_claims_found", "not_configured", "skipped", "error"
    ]
    query_used: str | None = None
    overall_verdict: str | None = None
    consensus_truth_percentage: float | None = Field(default=None, ge=0.0, le=100.0)
    reality_summary: str | None = None
    comparison_explanation: str | None = None
    fact_check_links: list[FactCheckLink] = Field(default_factory=list)
    tool_called: bool = False
    tool_query: str | None = None
    claims: list[FactCheckClaim] = Field(default_factory=list)
    most_accurate_media: MediaRealityScore | None = None
    media_ranking: list[MediaRealityScore] = Field(default_factory=list)
    persisted_fact_check_id: int | None = None
    detail: str | None = None


class ClaimSupportItem(BaseModel):
    """Links a sentence/claim in the consensus answer to supporting source fragments."""

    claim_text: str
    cited_ids: list[str] = Field(default_factory=list)
    support_score: float = Field(..., ge=0.0, le=1.0)
    supported: bool


class ExplainabilitySummary(BaseModel):
    """Relevance calibration, citation coverage, and answer groundedness metrics."""

    groundedness_score: float = Field(..., ge=0.0, le=1.0)
    citation_coverage_ratio: float = Field(..., ge=0.0, le=1.0)
    mean_source_similarity_pct: float = Field(..., ge=0.0, le=100.0)
    max_source_similarity_pct: float = Field(..., ge=0.0, le=100.0)
    lexical_overlap_ratio: float = Field(..., ge=0.0, le=1.0)
    relevance_metric_explanation: str
    claim_supports: list[ClaimSupportItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class RetrievalTraceFragment(BaseModel):
    """Summary of one retrieved fragment inside the RAG knowledge-base trace."""

    citation_id: str
    article_id: str
    media: str
    title: str
    cosine_score: float
    similarity_pct: float
    matched_terms: list[str] = Field(default_factory=list)
    chunk_id: str


class RetrievalTrace(BaseModel):
    """Visible trace of how the assistant queried the knowledge base and built the prompt."""

    query: str
    extracted_stems: list[str] = Field(default_factory=list)
    embedding_model: str
    embedding_dims: int
    es_index: str
    filters_applied: dict[str, Any] = Field(default_factory=dict)
    similarity_threshold_cosine: float
    similarity_threshold_pct: float
    es_total_hits: int
    hits_above_threshold: int
    hits_after_lexical_guard: int
    selected_articles_count: int
    synthesis_mode: str
    abstained: bool
    fragments: list[RetrievalTraceFragment] = Field(default_factory=list)
    prompt_preview: str | None = None


class QueryResponse(BaseModel):
    """Full response delivered to the web portal for a user question."""

    question: str
    found: bool
    abstained: bool = False
    abstention_reason: str | None = None
    ai_notice: str = (
        "Estás hablando con un asistente de IA. Puede cometer errores. "
        "Contrasta siempre la información con las fuentes originales."
    )
    answer: str
    consensus_summary: str
    synthesis_mode: Literal["llm", "extractive_fallback", "no_results", "abstained"]
    similarity_threshold_used: float = 0.40
    similarity_threshold_pct: float = 70.0
    media_count: int
    media_outlets: list[MediaOutletSummary] = Field(default_factory=list)
    sources: list[SourceArticle] = Field(default_factory=list)
    fact_check: FactCheckSummary
    explainability: ExplainabilitySummary | None = None
    retrieval_trace: RetrievalTrace | None = None
    timings_ms: dict[str, int] = Field(default_factory=dict)


class HealthDependency(BaseModel):
    """Readiness status for one downstream service."""

    status: Literal["ok", "degraded", "error", "not_configured"]
    detail: dict[str, Any] | str | None = None


class HealthResponse(BaseModel):
    """API and downstream dependencies health payload."""

    status: Literal["ok", "degraded"]
    service: str
    version: str
    dependencies: dict[str, HealthDependency]


class DailyArticleItem(BaseModel):
    """Daily news report item from PostgreSQL."""

    published_date: date | None = None
    media: str
    topic: str
    article_id: str
    title: str
    url: str
    word_count: int
    published_at_utc: datetime | None = None


class MediaStatsItem(BaseModel):
    """Aggregated outlet stats from PostgreSQL."""

    media: str
    display_name: str
    articles: int
    total_words: int
    avg_words: float | None = None
    oldest_date: date | None = None
    newest_date: date | None = None


class ArticleSearchItem(BaseModel):
    """Full-text PostgreSQL article search item."""

    article_id: str
    media: str
    topic: str
    section: str | None = None
    title: str
    url: str
    published_at_utc: datetime | None = None
    word_count: int
    rank: float
    snippet: str


class StoredFactCheckItem(BaseModel):
    """Persisted fact-check row from PostgreSQL."""

    fact_check_id: int
    article_id: str | None = None
    claim_text: str
    verdict: str
    confidence: float | None = None
    source_api: str | None = None
    explanation: str | None = None
    evidence_urls: list[str] = Field(default_factory=list)
    checked_at: datetime


class ArticleDetailResponse(BaseModel):
    """Detailed article view enriched with authors, tags, and fact checks."""

    article_id: str
    media: str
    media_display_name: str
    topic: str
    topic_display_name: str
    section: str | None = None
    title: str
    description: str | None = None
    url: str
    language: str
    image_url: str | None = None
    body: str
    published_at_utc: datetime | None = None
    published_date: date | None = None
    word_count: int
    authors: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    fact_checks: list[StoredFactCheckItem] = Field(default_factory=list)
