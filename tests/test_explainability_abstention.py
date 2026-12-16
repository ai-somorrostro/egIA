"""Unit and endpoint tests for RAG explainability, knowledge-base trace, and explicit abstention."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from api.config import APISettings, FactCheckConfig
from api.dependencies import AppContainer
from api.main import create_app
from api.schemas import FactCheckSummary, SourceArticle, SourceChunk
from api.services.fact_check import FactCheckService
from api.services.pipeline import QueryPipelineService
from api.services.retrieval import RetrievalResult, SemanticRetriever
from api.services.synthesis import ABSTENTION_TEXT, NewsConsensusSynthesizer
from rag.embeddings import VLLMEmbeddingClient
from storage.postgres.db import PostgresConfig


def _sample_sources(score: float = 0.86) -> list[SourceArticle]:
    return [
        SourceArticle(
            citation_id="P1",
            article_id="art_1",
            media="elpais",
            media_display_name="El País",
            authors=["Ana Pérez"],
            title="Ayudas al transporte público en 2027",
            url="https://elpais.com/economia/transporte.html",
            published_at="2026-12-16T08:00:00+00:00",
            topic="economia",
            score=score,
            matched_terms=["ayudas", "transporte"],
            snippet="El Ministerio prorrogó los descuentos del transporte público hasta junio.",
            chunks=[
                SourceChunk(
                    chunk_id="art_1:0",
                    chunk_index=0,
                    chunk_text="El Ministerio prorrogó los descuentos del transporte público hasta junio.",
                    score=score,
                )
            ],
        ),
        SourceArticle(
            citation_id="P2",
            article_id="art_2",
            media="rtve",
            media_display_name="RTVE Noticias",
            authors=["Luis Martín"],
            title="Descuentos en cercanías y metro continuarán",
            url="https://www.rtve.es/noticias/descuentos.shtml",
            published_at="2026-12-16T09:00:00+00:00",
            topic="economia",
            score=score - 0.05,
            matched_terms=["descuentos", "transporte"],
            snippet="Los abonos de cercanías mantienen la bonificación durante el primer semestre.",
            chunks=[
                SourceChunk(
                    chunk_id="art_2:0",
                    chunk_index=0,
                    chunk_text="Los abonos de cercanías mantienen la bonificación durante el primer semestre.",
                    score=score - 0.05,
                )
            ],
        ),
    ]


def _make_client(
    *,
    sources: list[SourceArticle],
    answer: str,
    threshold: float = 0.40,
    total_hits: int = 10,
) -> tuple[TestClient, MagicMock]:
    retriever = MagicMock(spec=SemanticRetriever)
    retriever.retrieve.return_value = RetrievalResult(
        query_vector=[0.1] * 1024,
        articles=sources,
        total_hits=total_hits,
        similarity_threshold=threshold,
        extracted_stems=["ayuda", "trans"],
        hits_above_threshold=len(sources),
        hits_after_lexical_guard=len(sources),
        filters_applied={"topic": "economia"},
        es_index="egia-articles-chunks",
        embedding_model="nvidia/Nemotron-3.5-Embed-8B-BF16",
        embedding_dims=1024,
    )

    synthesizer = MagicMock(spec=NewsConsensusSynthesizer)
    synthesizer.synthesize.return_value = MagicMock(
        answer=answer,
        mode="llm",
        messages=[
            {"role": "system", "content": "system prompt"},
            {"role": "user", "content": "context [P1] [P2]"},
        ],
    )

    fact_checker = MagicMock(spec=FactCheckService)
    fact_checker.check_and_rank.return_value = FactCheckSummary(status="skipped")

    pipeline = QueryPipelineService(
        retriever=retriever,
        synthesizer=synthesizer,
        fact_checker=fact_checker,
    )
    container = AppContainer(
        settings=APISettings(
            postgres=PostgresConfig(password="secret"),
            fact_check=FactCheckConfig(api_key=""),
        ),
        embedding_client=MagicMock(spec=VLLMEmbeddingClient),
        es_client=MagicMock(),
        pipeline_service=pipeline,
    )
    return TestClient(create_app(container=container)), synthesizer


class ExplainabilityAndAbstentionTests(unittest.TestCase):
    def test_query_returns_explainability_claim_supports_and_trace_with_prompt(self) -> None:
        client, _ = _make_client(
            sources=_sample_sources(),
            answer=(
                "El Ministerio prorrogó los descuentos del transporte público hasta junio [P1]. "
                "Los abonos de cercanías mantienen su bonificación en el primer semestre [P2]."
            ),
        )
        with client:
            resp = client.post(
                "/api/v1/query",
                json={
                    "question": "¿Se mantienen las ayudas al transporte?",
                    "include_fact_check": False,
                    "include_trace": True,
                },
            )
            home = client.get("/")
            js = client.get("/static/app.js")

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertFalse(body["abstained"])
        self.assertIsNone(body["abstention_reason"])

        exp = body["explainability"]
        self.assertGreaterEqual(exp["groundedness_score"], 0.9)
        self.assertEqual(exp["citation_coverage_ratio"], 1.0)
        self.assertGreater(exp["lexical_overlap_ratio"], 0.4)
        self.assertEqual(len(exp["claim_supports"]), 2)
        self.assertEqual(exp["claim_supports"][0]["cited_ids"], ["P1"])
        self.assertEqual(exp["claim_supports"][1]["cited_ids"], ["P2"])

        trace = body["retrieval_trace"]
        self.assertEqual(trace["embedding_dims"], 1024)
        self.assertEqual(trace["es_total_hits"], 10)
        self.assertEqual(trace["selected_articles_count"], 2)
        self.assertEqual(len(trace["fragments"]), 2)
        self.assertIn("[SYSTEM]", trace["prompt_preview"])

        self.assertIn('id="explainability-details"', home.text)
        self.assertIn('id="include-trace-toggle"', home.text)
        self.assertIn("renderExplainabilityBlock", js.text)

    def test_abstains_when_llm_signals_insufficient_context(self) -> None:
        client, _ = _make_client(
            sources=_sample_sources(),
            answer=f"{ABSTENTION_TEXT} Los pasajes no mencionan cifras de presupuesto.",
        )
        with client:
            resp = client.post(
                "/api/v1/query",
                json={"question": "¿Cuál fue el presupuesto exacto?", "include_fact_check": False},
            )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["abstained"])
        self.assertEqual(body["abstention_reason"], "insufficient_context")
        self.assertEqual(body["explainability"]["groundedness_score"], 0.0)
        self.assertIsNone(body["retrieval_trace"]["prompt_preview"])

    def test_abstains_before_llm_when_scores_are_below_threshold(self) -> None:
        client, synthesizer = _make_client(
            sources=_sample_sources(score=0.30),
            answer="No debería llamarse",
            threshold=0.45,
        )
        with client:
            resp = client.post(
                "/api/v1/query",
                json={"question": "¿Qué pasó ayer en Marte?", "include_fact_check": False},
            )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["abstained"])
        self.assertEqual(body["abstention_reason"], "below_similarity_threshold")
        self.assertEqual(body["synthesis_mode"], "abstained")
        synthesizer.synthesize.assert_not_called()


if __name__ == "__main__":
    unittest.main()
