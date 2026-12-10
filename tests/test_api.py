"""Unit and endpoint tests for the egIA FastAPI infrastructure."""

from __future__ import annotations

import math
import os
import unittest
from contextlib import contextmanager
from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from api.config import APISettings, FactCheckConfig, LLMConfig, RAGConfig
from api.dependencies import AppContainer
from api.main import create_app
from api.schemas import QueryRequest, SourceArticle, SourceChunk
from api.services.fact_check import (
    FactCheckService,
    GoogleFactCheckClient,
    normalize_textual_rating,
)
from api.services.pipeline import NO_RESULTS_MESSAGE, QueryPipelineService
from api.services.retrieval import SemanticRetriever, _clean_snippet_markdown
from api.services.synthesis import LLMChatClient, NewsConsensusSynthesizer
from agent.loop import FactCheckAgentLoop
from agent.tools.google_fact_check import (
    GOOGLE_FACT_CHECK_TOOL_NAME,
    GoogleFactCheckTool,
)
from rag.embeddings import EmbeddingConfig, VLLMEmbeddingClient
from storage.elastic.sync import ElasticConfig
from storage.postgres.db import PostgresConfig


def _unit_vec(index: int = 0, dims: int = 1024) -> list[float]:
    vec = [0.0] * dims
    vec[index] = 1.0
    return vec


class ConfigAndRatingTests(unittest.TestCase):
    def test_llm_endpoint_normalization(self) -> None:
        self.assertEqual(
            LLMConfig(base_url="http://localhost:8001/v1").chat_completions_endpoint,
            "http://localhost:8001/v1/chat/completions",
        )
        self.assertEqual(
            LLMConfig(base_url="http://localhost:8001").chat_completions_endpoint,
            "http://localhost:8001/v1/chat/completions",
        )

    def test_normalize_textual_rating_variants(self) -> None:
        self.assertEqual(normalize_textual_rating("Verdadero"), ("true", 1.0))
        self.assertEqual(normalize_textual_rating("Mayormente cierto"), ("mostly_true", 0.75))
        self.assertEqual(normalize_textual_rating("Media verdad"), ("mixed", 0.5))
        self.assertEqual(normalize_textual_rating("Engañoso"), ("mostly_false", 0.25))
        self.assertEqual(normalize_textual_rating("Falso / Bulo"), ("false", 0.0))
        self.assertEqual(normalize_textual_rating("Desconocido"), ("unverified", None))
        self.assertEqual(normalize_textual_rating(None), ("unverified", None))

    def test_clean_snippet_markdown_removes_markers(self) -> None:
        raw = "### Titular\nEl **Gobierno** aprobó [ayudas](https://elpais.com) de *250 euros*."
        self.assertEqual(
            _clean_snippet_markdown(raw),
            "Titular El Gobierno aprobó ayudas de 250 euros.",
        )

    def test_rag_config_defaults_to_70_percent_threshold(self) -> None:
        cfg = RAGConfig()
        self.assertAlmostEqual(cfg.similarity_threshold, 0.40, places=5)
        self.assertEqual(cfg.top_articles, 25)
        self.assertEqual(cfg.top_k_chunks, 100)


class SemanticRetrieverTests(unittest.TestCase):
    def test_retrieve_embeds_query_queries_es_and_enriches_authors(self) -> None:
        emb_client = MagicMock(spec=VLLMEmbeddingClient)
        emb_client.config = EmbeddingConfig(dims=1024)
        emb_client.embed_texts.return_value = [_unit_vec(0)]

        es_client = MagicMock()
        es_client.indices.exists.return_value = True
        es_client.search.return_value = {
            "hits": {
                "hits": [
                    {
                        "_id": "art_1:0:v1",
                        "_score": 0.90,  # cosine = 0.80
                        "_source": {
                            "article_id": "art_1",
                            "chunk_id": "art_1:0",
                            "chunk_index": 0,
                            "media": "elpais",
                            "topic": "economia",
                            "section": "Economía",
                            "title": "El Gobierno aprueba nuevas ayudas al alquiler",
                            "url": "https://elpais.com/economia/2026-11-30/ayudas.html",
                            "published_at": "2026-11-30T10:00:00+00:00",
                            "chunk_text": "El Consejo de Ministros aprobó ayudas de hasta 250 euros.",
                        },
                    },
                    {
                        "_id": "art_2:0:v1",
                        "_score": 0.85,  # cosine = 0.70
                        "_source": {
                            "article_id": "art_2",
                            "chunk_id": "art_2:0",
                            "chunk_index": 0,
                            "media": "rtve",
                            "topic": "economia",
                            "section": "Economía",
                            "title": "Nuevas medidas para vivienda en 2027",
                            "url": "https://www.rtve.es/noticias/20261130/vivienda/1.shtml",
                            "published_at": "2026-11-30T11:00:00+00:00",
                            "chunk_text": "Las comunidades gestionarán las solicitudes desde enero.",
                        },
                    },
                    {
                        "_id": "art_low:0:v1",
                        "_score": 0.60,  # cosine = 0.20 < threshold 0.45
                        "_source": {
                            "article_id": "art_low",
                            "chunk_id": "art_low:0",
                            "chunk_index": 0,
                            "media": "okdiario",
                            "topic": "sociedad",
                            "title": "Noticia sin relación",
                            "url": "https://okdiario.com/sociedad/x-123456",
                            "chunk_text": "Contenido irrelevante.",
                        },
                    },
                ]
            }
        }

        @contextmanager
        def fake_pg_conn(_cfg: PostgresConfig):
            yield MagicMock()

        pg_metadata = {
            "art_1": {
                "article_id": "art_1",
                "media": "elpais",
                "media_display_name": "El País",
                "authors": ["Laura Gómez", "Pedro Ruiz"],
                "title": "El Gobierno aprueba nuevas ayudas al alquiler",
                "url": "https://elpais.com/economia/2026-11-30/ayudas.html",
                "published_at_utc": datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc),
                "topic": "economia",
                "section": "Economía",
            }
        }

        retriever = SemanticRetriever(
            embedding_client=emb_client,
            es_client=es_client,
            es_config=ElasticConfig(index_name="egia-articles-chunks"),
            rag_config=RAGConfig(similarity_threshold=0.45, top_articles=5),
            pg_config=PostgresConfig(password="secret"),
            pg_connection_factory=fake_pg_conn,
        )

        with patch("api.services.retrieval.get_articles_metadata_by_ids", return_value=pg_metadata):
            res = retriever.retrieve(
                "¿Qué ayudas al alquiler se aprobaron?",
                media=["elpais", "rtve"],
                topic="economia",
                date_from=date(2026, 11, 1),
            )

        emb_client.embed_texts.assert_called_once_with(
            ["¿Qué ayudas al alquiler se aprobaron?"], role="query"
        )
        self.assertEqual(len(res.articles), 2)
        self.assertEqual(res.articles[0].article_id, "art_1")
        self.assertEqual(res.articles[0].authors, ["Laura Gómez", "Pedro Ruiz"])
        self.assertEqual(res.articles[0].media_display_name, "El País")
        self.assertAlmostEqual(res.articles[0].score, 0.80, places=5)
        self.assertEqual(res.articles[1].article_id, "art_2")
        self.assertEqual(res.articles[1].media_display_name, "RTVE Noticias")
        self.assertEqual(res.articles[1].authors, [])

        _, search_kwargs = es_client.search.call_args
        self.assertEqual(search_kwargs["index"], "egia-articles-chunks")
        self.assertIn("filter", search_kwargs["knn"])

    def test_retrieve_returns_empty_when_index_missing(self) -> None:
        emb_client = MagicMock(spec=VLLMEmbeddingClient)
        emb_client.embed_texts.return_value = [_unit_vec(0)]
        es_client = MagicMock()
        es_client.indices.exists.return_value = False

        retriever = SemanticRetriever(
            embedding_client=emb_client,
            es_client=es_client,
            es_config=ElasticConfig(),
            rag_config=RAGConfig(),
        )
        res = retriever.retrieve("Pregunta sin índice")
        self.assertEqual(res.articles, [])
        es_client.search.assert_not_called()

    def test_retrieve_filters_unrelated_borderline_hits_via_lexical_guard(self) -> None:
        emb_client = MagicMock(spec=VLLMEmbeddingClient)
        emb_client.config = EmbeddingConfig(dims=1024)
        emb_client.embed_texts.return_value = [_unit_vec(0)]

        es_client = MagicMock()
        es_client.indices.exists.return_value = True
        es_client.search.return_value = {
            "hits": {
                "hits": [
                    {
                        "_id": "art_unrelated:0:v1",
                        "_score": 0.71,  # cosine = 0.42 (borderline > 0.40)
                        "_source": {
                            "article_id": "art_unrelated",
                            "chunk_id": "art_unrelated:0",
                            "chunk_index": 0,
                            "media": "larazon",
                            "topic": "sociedad",
                            "title": "¿Hay restos de monjes tras las paredes de Tirso de Molina?",
                            "url": "https://larazon.es/madrid/monjes.html",
                            "chunk_text": "Hallazgo histórico en el centro de la capital.",
                        },
                    },
                    {
                        "_id": "art_match:0:v1",
                        "_score": 0.75,  # cosine = 0.50
                        "_source": {
                            "article_id": "art_match",
                            "chunk_id": "art_match:0",
                            "chunk_index": 0,
                            "media": "rtve",
                            "topic": "sociedad",
                            "title": "Los unicornios no existen, desmiente el zoo",
                            "url": "https://rtve.es/unicornios.html",
                            "chunk_text": "Es falso que haya unicornios sueltos en el parque.",
                        },
                    },
                ]
            }
        }

        retriever = SemanticRetriever(
            embedding_client=emb_client,
            es_client=es_client,
            es_config=ElasticConfig(index_name="egia-articles-chunks"),
            rag_config=RAGConfig(similarity_threshold=0.40, top_articles=10),
        )
        res = retriever.retrieve("¿Hay unicornios sueltos en el parque?")
        self.assertEqual([a.article_id for a in res.articles], ["art_match"])


class SynthesisAndFactCheckTests(unittest.TestCase):
    def _sample_sources(self) -> list[SourceArticle]:
        return [
            SourceArticle(
                citation_id="P1",
                article_id="art_rtve",
                media="rtve",
                media_display_name="RTVE Noticias",
                authors=["Marta López"],
                title="Las autoridades desmienten el bulo sobre el cierre de colegios",
                url="https://www.rtve.es/noticias/20261130/colegios/1.shtml",
                published_at="2026-11-30T10:00:00+00:00",
                topic="sociedad",
                score=0.86,
                snippet=(
                    "Es falso que se cierren los colegios mañana; la consejería desmiente "
                    "el mensaje viral y confirma actividad lectiva normal."
                ),
                chunks=[
                    SourceChunk(
                        chunk_id="art_rtve:0",
                        chunk_index=0,
                        chunk_text=(
                            "Es falso que se cierren los colegios mañana; la consejería desmiente "
                            "el mensaje viral y confirma actividad lectiva normal."
                        ),
                        score=0.86,
                    )
                ],
            ),
            SourceArticle(
                citation_id="P2",
                article_id="art_other",
                media="okdiario",
                media_display_name="OKDIARIO",
                authors=["Redacción"],
                title="Alerta por posible cierre total de colegios mañana en toda la región",
                url="https://okdiario.com/espana/cierre-colegios-999999",
                published_at="2026-11-30T09:30:00+00:00",
                topic="sociedad",
                score=0.82,
                snippet="Circula la noticia de un cierre total de colegios mañana en toda la región.",
                chunks=[
                    SourceChunk(
                        chunk_id="art_other:0",
                        chunk_index=0,
                        chunk_text="Circula la noticia de un cierre total de colegios mañana en toda la región.",
                        score=0.82,
                    )
                ],
            ),
        ]

    def test_synthesizer_uses_llm_and_falls_back_to_extractive(self) -> None:
        sources = self._sample_sources()

        session_ok = MagicMock()
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": "La mayoría de fuentes confirma actividad normal y desmiente el cierre [P1]."
                    }
                }
            ]
        }
        session_ok.post.return_value = resp_ok

        synth = NewsConsensusSynthesizer(
            config=LLMConfig(fallback_mode="extractive"),
            chat_client=LLMChatClient(LLMConfig(), session=session_ok),
        )
        res = synth.synthesize("¿Se cierran los colegios mañana?", sources)
        self.assertEqual(res.mode, "llm")
        self.assertIn("[P1]", res.answer)

        session_fail = MagicMock()
        session_fail.post.side_effect = ConnectionError("LLM offline")
        synth_fallback = NewsConsensusSynthesizer(
            config=LLMConfig(fallback_mode="extractive"),
            chat_client=LLMChatClient(LLMConfig(), session=session_fail),
        )
        res_fb = synth_fallback.synthesize("¿Se cierran los colegios mañana?", sources)
        self.assertEqual(res_fb.mode, "extractive_fallback")
        self.assertIn("[P1]", res_fb.answer)
        self.assertIn("RTVE Noticias", res_fb.answer)

    def test_fact_check_ranks_debunking_media_closest_to_reality_and_persists(self) -> None:
        sources = self._sample_sources()
        session = MagicMock()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {
            "claims": [
                {
                    "text": "Se cierran todos los colegios mañana en toda la región",
                    "claimant": "Redes sociales",
                    "claimDate": "2026-11-30T08:00:00Z",
                    "claimReview": [
                        {
                            "publisher": {"name": "Maldita.es", "site": "maldita.es"},
                            "url": "https://maldita.es/bulo-colegios",
                            "title": "Es falso que se vayan a cerrar los colegios mañana",
                            "reviewDate": "2026-11-30T11:00:00Z",
                            "textualRating": "Falso",
                            "languageCode": "es",
                        }
                    ],
                }
            ]
        }
        session.get.return_value = resp

        emb_client = MagicMock(spec=VLLMEmbeddingClient)
        # 2 media texts + 1 claim text -> both have high similarity to the claim topic
        v_rtve = [0.9, math.sqrt(1 - 0.81)] + [0.0] * 1022
        v_ok = [0.9, math.sqrt(1 - 0.81)] + [0.0] * 1022
        v_claim = [1.0] + [0.0] * 1023
        emb_client.embed_texts.return_value = [v_rtve, v_ok, v_claim]

        @contextmanager
        def fake_pg_conn(_cfg: PostgresConfig):
            yield MagicMock()

        fc_cfg = FactCheckConfig(api_key="test-google-key", persist_to_postgres=True)
        fc_service = FactCheckService(
            config=fc_cfg,
            client=GoogleFactCheckClient(fc_cfg, session=session),
            embedding_client=emb_client,
            pg_config=PostgresConfig(password="secret"),
            pg_connection_factory=fake_pg_conn,
        )

        with patch("api.services.fact_check.save_fact_check", return_value=77) as mock_save:
            summary = fc_service.check_and_rank("¿Se cierran los colegios mañana?", sources)

        self.assertEqual(summary.status, "checked")
        self.assertEqual(summary.overall_verdict, "false")
        self.assertIsNotNone(summary.most_accurate_media)
        assert summary.most_accurate_media is not None
        self.assertEqual(summary.most_accurate_media.media, "rtve")
        self.assertEqual(summary.most_accurate_media.media_display_name, "RTVE Noticias")
        self.assertGreater(
            summary.media_ranking[0].reality_score,
            summary.media_ranking[1].reality_score,
        )
        self.assertEqual(summary.persisted_fact_check_id, 77)
        self.assertEqual(summary.most_accurate_media.alignment_percentage, round(summary.most_accurate_media.reality_score * 100, 1))
        self.assertEqual(summary.fact_check_links[0].url, "https://maldita.es/bulo-colegios")
        self.assertIsNotNone(summary.reality_summary)
        self.assertIsNotNone(summary.consensus_truth_percentage)
        mock_save.assert_called_once()

    def test_fact_check_tool_and_agent_loop_with_tool_calls(self) -> None:
        sources = self._sample_sources()
        fc_session = MagicMock()
        fc_resp = MagicMock()
        fc_resp.status_code = 200
        fc_resp.json.return_value = {
            "claims": [
                {
                    "text": "Se cierran todos los colegios mañana",
                    "claimant": "Redes sociales",
                    "claimDate": "2026-11-30T08:00:00Z",
                    "claimReview": [
                        {
                            "publisher": {"name": "Maldita.es", "site": "maldita.es"},
                            "url": "https://maldita.es/bulo-colegios",
                            "title": "No se cierran los colegios mañana",
                            "reviewDate": "2026-11-30T11:00:00Z",
                            "textualRating": "Falso",
                            "languageCode": "es",
                        }
                    ],
                }
            ]
        }
        fc_session.get.return_value = fc_resp

        llm_session = MagicMock()
        first_llm_resp = MagicMock()
        first_llm_resp.status_code = 200
        first_llm_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": GOOGLE_FACT_CHECK_TOOL_NAME,
                                    "arguments": '{"query": "cierre de colegios mañana", "language_code": "es"}',
                                },
                            }
                        ],
                    }
                }
            ]
        }
        second_llm_resp = MagicMock()
        second_llm_resp.status_code = 200
        second_llm_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": (
                            '{"consensus_truth_percentage": 88.5, '
                            '"reality_summary": "Los colegios abrirán con normalidad; el cierre es un bulo.", '
                            '"comparison_explanation": "El consenso mayoritario coincide con el desmentido de Maldita.es."}'
                        ),
                    }
                }
            ]
        }
        llm_session.post.side_effect = [first_llm_resp, second_llm_resp]

        fc_cfg = FactCheckConfig(api_key="test-google-key", persist_to_postgres=False)
        fc_tool = GoogleFactCheckTool(
            config=fc_cfg,
            client=GoogleFactCheckClient(fc_cfg, session=fc_session),
        )
        self.assertEqual(fc_tool.schema["function"]["name"], GOOGLE_FACT_CHECK_TOOL_NAME)

        loop = FactCheckAgentLoop(
            fact_check_tool=fc_tool,
            chat_client=LLMChatClient(LLMConfig(), session=llm_session),
        )
        result = loop.run(
            question="¿Se cierran los colegios mañana?",
            consensus_summary="RTVE desmiente el cierre y confirma clases normales [P1].",
        )
        self.assertTrue(result.tool_called)
        self.assertTrue(result.llm_invoked_tool)
        self.assertEqual(result.execution.query_used, "cierre de colegios mañana")
        self.assertAlmostEqual(result.consensus_truth_percentage or 0.0, 88.5, places=1)
        self.assertIn("bulo", result.reality_summary or "")

        # Also test graceful fallback when LLM server rejects `tools` with HTTP 400.
        llm_400_session = MagicMock()
        bad_req_resp = MagicMock()
        bad_req_resp.status_code = 400
        kw_resp = MagicMock()
        kw_resp.status_code = 200
        kw_resp.json.return_value = {
            "choices": [{"message": {"role": "assistant", "content": "cierre colegios"}}]
        }
        fallback_ok_resp = MagicMock()
        fallback_ok_resp.status_code = 200
        fallback_ok_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": (
                            '{"consensus_truth_percentage": 84.0, '
                            '"reality_summary": "Actividad lectiva normal según verificación.", '
                            '"comparison_explanation": "El consenso refleja el desmentido."}'
                        ),
                    }
                }
            ]
        }
        llm_400_session.post.side_effect = [bad_req_resp, kw_resp, fallback_ok_resp]

        fc_service = FactCheckService(
            config=fc_cfg,
            client=GoogleFactCheckClient(fc_cfg, session=fc_session),
            chat_client=LLMChatClient(LLMConfig(), session=llm_400_session),
        )
        summary = fc_service.check_and_rank(
            "¿Se cierran los colegios mañana?",
            sources,
            consensus_summary="RTVE desmiente el cierre [P1].",
        )
        self.assertTrue(summary.tool_called)
        self.assertEqual(summary.consensus_truth_percentage, 84.0)
        self.assertEqual(summary.fact_check_links[0].url, "https://maldita.es/bulo-colegios")

    def test_fact_check_filters_out_unrelated_claims(self) -> None:
        from api.schemas import FactCheckClaim, FactCheckReview

        emb_client = MagicMock(spec=VLLMEmbeddingClient)
        # First call embeds [question], second embeds [claim_1, claim_2]
        v_q = [1.0, 0.0] + [0.0] * 1022
        v_unrelated = [0.29, math.sqrt(1 - 0.29 ** 2)] + [0.0] * 1022
        v_relevant = [0.44, math.sqrt(1 - 0.44 ** 2)] + [0.0] * 1022
        emb_client.embed_texts.side_effect = [[v_q], [v_unrelated, v_relevant]]

        fc_service = FactCheckService(
            config=FactCheckConfig(api_key="test-key", persist_to_postgres=False),
            embedding_client=emb_client,
        )
        claims = [
            FactCheckClaim(
                text="El Gobierno de Trump ha financiado a Marruecos con 40 millones de dólares para recuperar Ceuta y Melilla mientras critica una invasión migratoria",
                reviews=[
                    FactCheckReview(
                        publisher_name="Maldita.es",
                        title="Qué sabemos de los 40 millones de dólares",
                        textual_rating="Contexto",
                        verdict="unverified",
                    )
                ],
            ),
            FactCheckClaim(
                text="Europa se enfrenta a una oleada masiva de inmigración por las fronteras de Ceuta",
                reviews=[
                    FactCheckReview(
                        publisher_name="Newtral",
                        title="No es una oleada masiva ni una invasión en Ceuta",
                        textual_rating="Engañoso",
                        verdict="mostly_false",
                        truth_score=0.25,
                    )
                ],
            ),
        ]
        filtered = fc_service._filter_and_rank_claims(
            "¿Es cierto que en Ceuta ha habido una invasión?",
            claims,
        )
        self.assertEqual(len(filtered), 1)
        self.assertIn("oleada masiva", filtered[0].text)


class FastAPIEndpointTests(unittest.TestCase):
    def _build_test_client(
        self,
        *,
        sources: list[SourceArticle] | None = None,
    ) -> TestClient:
        sample_sources = sources if sources is not None else [
            SourceArticle(
                citation_id="P1",
                article_id="art_1",
                media="elpais",
                media_display_name="El País",
                authors=["Ana Pérez"],
                title="El Congreso aprueba la reforma energética",
                url="https://elpais.com/economia/2026-11-30/reforma.html",
                published_at="2026-11-30T10:00:00+00:00",
                topic="economia",
                score=0.88,
                snippet="La reforma energética recibió mayoría absoluta en el Congreso.",
                chunks=[
                    SourceChunk(
                        chunk_id="art_1:0",
                        chunk_index=0,
                        chunk_text="La reforma energética recibió mayoría absoluta en el Congreso.",
                        score=0.88,
                    )
                ],
            )
        ]

        retriever = MagicMock(spec=SemanticRetriever)
        retriever.retrieve.return_value = MagicMock(
            query_vector=_unit_vec(0),
            articles=sample_sources,
            total_hits=len(sample_sources),
        )

        synthesizer = MagicMock(spec=NewsConsensusSynthesizer)
        synthesizer.synthesize.return_value = MagicMock(
            answer="Las noticias coinciden en que el Congreso aprobó la reforma energética [P1].",
            mode="llm",
        )

        fact_checker = MagicMock(spec=FactCheckService)
        from api.schemas import FactCheckSummary, MediaRealityScore

        fact_checker.check_and_rank.return_value = FactCheckSummary(
            status="checked",
            query_used="¿Se aprobó la reforma energética?",
            overall_verdict="true",
            claims=[],
            most_accurate_media=MediaRealityScore(
                media="elpais",
                media_display_name="El País",
                reality_score=0.91,
                alignment_label="muy_cercano",
                supporting_articles=1,
                reason="El País (0.91/1.00): coincide con afirmación verificada como cierta (Newtral).",
                article_urls=["https://elpais.com/economia/2026-11-30/reforma.html"],
            ),
            media_ranking=[],
        )

        pipeline = QueryPipelineService(
            retriever=retriever,
            synthesizer=synthesizer,
            fact_checker=fact_checker,
        )
        settings = APISettings(
            postgres=PostgresConfig(password="secret"),
            fact_check=FactCheckConfig(api_key="test-key"),
        )
        es_client = MagicMock()
        es_client.cluster.health.return_value = {
            "cluster_name": "egia",
            "status": "green",
            "number_of_nodes": 3,
        }
        es_client.indices.exists.return_value = True
        es_client.count.return_value = {"count": 100}

        container = AppContainer(
            settings=settings,
            embedding_client=MagicMock(spec=VLLMEmbeddingClient),
            es_client=es_client,
            pipeline_service=pipeline,
        )
        app = create_app(container=container)
        return TestClient(app)

    def test_post_query_returns_consensus_fact_check_and_sources(self) -> None:
        with self._build_test_client() as client:
            resp = client.post(
                "/api/v1/query",
                json={"question": "¿Se aprobó la reforma energética?"},
            )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["found"])
        self.assertEqual(body["synthesis_mode"], "llm")
        self.assertIn("El País", body["answer"])
        self.assertIn("Ana Pérez", body["answer"])
        self.assertIn("https://elpais.com/economia/2026-11-30/reforma.html", body["answer"])
        self.assertEqual(body["sources"][0]["authors"], ["Ana Pérez"])
        self.assertEqual(body["sources"][0]["similarity_percentage"], 94.0)
        self.assertEqual(body["media_outlets"][0]["media"], "elpais")
        self.assertEqual(body["fact_check"]["most_accurate_media"]["media"], "elpais")
        self.assertEqual(body["fact_check"]["most_accurate_media"]["alignment_percentage"], 91.0)

    def test_post_query_accepts_top_articles_up_to_200(self) -> None:
        with self._build_test_client() as client:
            ok_resp = client.post(
                "/api/v1/query",
                json={"question": "¿Qué pasó hoy?", "top_articles": 150},
            )
            too_many = client.post(
                "/api/v1/query",
                json={"question": "¿Qué pasó hoy?", "top_articles": 250},
            )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(too_many.status_code, 422)

    def test_web_portal_serves_accessible_html_and_assets(self) -> None:
        with self._build_test_client() as client:
            home = client.get("/")
            css = client.get("/static/styles.css")
            js = client.get("/static/app.js")
            img_closed = client.get("/img/Reportero%20t%C3%ADtere%20con%20micr%C3%B3fono%20azul.png")
            img_half = client.get("/img/reportero_boca_mas_cerrada_transparente.png")
            img_open = client.get("/img/Reportero%20Muppet%20Hablando%20con%20Micr%C3%B3fono.png")

        self.assertEqual(home.status_code, 200)
        self.assertIn('lang="es"', home.text)
        self.assertIn("skip-link", home.text)
        self.assertNotIn("Servicios listos", home.text)
        self.assertNotIn("Contraste de prensa y verificación", home.text)
        self.assertIn('id="query-form"', home.text)
        self.assertIn('id="settings-toggle"', home.text)
        self.assertIn('id="filters-toggle"', home.text)
        self.assertIn('id="muppet-stage"', home.text)
        self.assertIn('id="nav-daily-btn"', home.text)
        self.assertIn('id="daily-media"', home.text)
        self.assertIn('id="daily-topic"', home.text)
        self.assertIn('id="nav-search-btn"', home.text)
        self.assertIn('id="nav-media-btn"', home.text)
        self.assertNotIn('id="nav-health-btn"', home.text)
        self.assertIn('id="article-modal"', home.text)
        self.assertIn("/static/app.js", home.text)
        self.assertEqual(css.status_code, 200)
        for token in ("#084c61", "#db504a", "#e3b505", "#4f6d7a", "#56a3a6"):
            self.assertIn(token, css.text)
        self.assertEqual(js.status_code, 200)
        for endpoint in (
            "/api/v1/query",
            "/api/v1/news/daily",
            "/api/v1/news/media",
            "/api/v1/news/search",
            "/api/v1/news/articles/",
        ):
            self.assertIn(endpoint, js.text)
        self.assertIn("formatLexicalSnippet", js.text)
        self.assertIn("search-hit", css.text)
        self.assertEqual(img_closed.status_code, 200)
        self.assertEqual(img_half.status_code, 200)
        self.assertEqual(img_open.status_code, 200)

    def test_post_query_no_results_returns_standard_message(self) -> None:
        with self._build_test_client(sources=[]) as client:
            resp = client.post(
                "/api/v1/query",
                json={
                    "question": "¿Qué ocurrió con un tema inexistente?",
                    "include_fact_check": False,
                },
            )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertFalse(body["found"])
        self.assertEqual(body["synthesis_mode"], "no_results")
        self.assertEqual(body["consensus_summary"], NO_RESULTS_MESSAGE)
        self.assertEqual(body["sources"], [])
        self.assertEqual(body["fact_check"]["status"], "skipped")

    def test_health_endpoint_reports_dependencies(self) -> None:
        with self._build_test_client() as client:
            with patch("api.routers.health.requests.get") as mock_get:
                ok_resp = MagicMock()
                ok_resp.status_code = 200
                mock_get.return_value = ok_resp
                with patch("api.routers.health.get_connection") as mock_pg:
                    conn = mock_pg.return_value.__enter__.return_value
                    conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (42,)
                    resp = client.get("/api/v1/health")

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["dependencies"]["elasticsearch"]["status"], "ok")
        self.assertEqual(body["dependencies"]["postgres"]["detail"]["articles_count"], 42)
        self.assertEqual(body["dependencies"]["google_fact_check"]["status"], "ok")

    def test_news_endpoints_and_article_404(self) -> None:
        with self._build_test_client() as client:
            with patch("api.routers.news.get_connection"):
                with patch(
                    "api.routers.news.get_daily_articles_report",
                    return_value=[
                        {
                            "published_date": date(2026, 11, 30),
                            "media": "elpais",
                            "topic": "economia",
                            "article_id": "art_1",
                            "title": "Titular diario",
                            "url": "https://elpais.com/a.html",
                            "word_count": 350,
                            "published_at_utc": datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc),
                        }
                    ],
                ) as mock_daily:
                    daily_resp = client.get("/api/v1/news/daily?media=elpais&topic=economia")
                with patch("api.routers.news.get_article_detail", return_value=None):
                    missing_resp = client.get("/api/v1/news/articles/nonexistent")

        self.assertEqual(daily_resp.status_code, 200)
        self.assertEqual(daily_resp.json()[0]["article_id"], "art_1")
        mock_daily.assert_called_once()
        self.assertEqual(mock_daily.call_args.kwargs["media_slug"], "elpais")
        self.assertEqual(mock_daily.call_args.kwargs["topic_slug"], "economia")
        self.assertEqual(missing_resp.status_code, 404)


if __name__ == "__main__":
    unittest.main()
