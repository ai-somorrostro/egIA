"""Unit tests for Markdown-aware chunking, vLLM 1024d embeddings, and Elasticsearch sync."""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import polars as pl

from rag.chunking import chunk_markdown_article
from rag.embeddings import (
    EmbeddingConfig,
    VLLMEmbeddingClient,
    format_embedding_input,
    truncate_and_normalize,
)
from rag.smoke_vllm import run_vllm_smoke
from storage.elastic.sync import (
    DEFAULT_MAPPING_PATH,
    DEFAULT_TEMPLATE_PATH,
    ElasticConfig,
    build_chunk_documents,
    build_es_client,
    check_elasticsearch_health,
    sync_parquet_to_elasticsearch,
)


def _l2_norm(vec: list[float]) -> float:
    return math.sqrt(sum(v * v for v in vec))


class ChunkingTests(unittest.TestCase):
    def test_single_chunk_fast_path_and_title_context(self) -> None:
        body = "## Contexto\n\nEl Congreso debatió hoy la nueva ley de vivienda con apoyo mayoritario."
        chunks = chunk_markdown_article(
            "art-1",
            body,
            title="Aprobada la nueva ley de vivienda",
            max_words=300,
            overlap_words=45,
        )
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].chunk_id, "art-1:0")
        self.assertEqual(chunks[0].chunk_index, 0)
        self.assertEqual(chunks[0].heading, "Contexto")
        self.assertIn("Aprobada la nueva ley de vivienda", chunks[0].embedding_text)
        self.assertNotIn("Aprobada la nueva ley de vivienda", chunks[0].chunk_text)

    def test_multi_chunk_respects_word_budget_and_overlap(self) -> None:
        p1 = " ".join(f"uno{i}" for i in range(180)) + "."
        p2 = " ".join(f"dos{i}" for i in range(180)) + "."
        p3 = " ".join(f"tres{i}" for i in range(180)) + "."
        body = f"## Parte A\n\n{p1}\n\n## Parte B\n\n{p2}\n\n{p3}"

        chunks = chunk_markdown_article(
            "art-2",
            body,
            title="Crónica larga",
            max_words=240,
            overlap_words=35,
        )
        self.assertGreaterEqual(len(chunks), 3)
        for idx, chunk in enumerate(chunks):
            self.assertEqual(chunk.chunk_index, idx)
            self.assertEqual(chunk.chunk_id, f"art-2:{idx}")
            self.assertLessEqual(chunk.word_count, 240)
            self.assertTrue(chunk.embedding_text.startswith("Crónica larga"))

    def test_oversized_paragraph_splits_on_sentences(self) -> None:
        sentences = [f"Oración número {i} con suficiente texto informativo." for i in range(60)]
        body = " ".join(sentences)
        chunks = chunk_markdown_article(
            "art-3",
            body,
            title="Párrafo largo",
            max_words=120,
            overlap_words=20,
        )
        self.assertGreater(len(chunks), 2)
        for chunk in chunks:
            self.assertLessEqual(chunk.word_count, 120)

    def test_strips_yaml_frontmatter(self) -> None:
        raw = "---\ntitle: Ignorar\narticle_id: x\n---\n\n# Titular\n\nContenido real del artículo con suficientes palabras."
        chunks = chunk_markdown_article("art-4", raw, title="Titular", max_words=300)
        self.assertEqual(len(chunks), 1)
        self.assertNotIn("article_id:", chunks[0].chunk_text)


class EmbeddingClientTests(unittest.TestCase):
    def test_truncate_and_normalize_4096_to_1024(self) -> None:
        raw_vec = [float((i % 7) + 1) for i in range(4096)]
        out = truncate_and_normalize(raw_vec, dims=1024)
        self.assertEqual(len(out), 1024)
        self.assertAlmostEqual(_l2_norm(out), 1.0, places=6)

    def test_truncate_raises_if_vector_too_short(self) -> None:
        with self.assertRaises(ValueError):
            truncate_and_normalize([1.0, 2.0, 3.0], dims=1024)

    def test_format_embedding_input_variants(self) -> None:
        self.assertEqual(
            format_embedding_input("hola", role="passage", input_format="prefix"),
            "passage: hola",
        )
        self.assertEqual(
            format_embedding_input("hola", role="query", input_format="prefix"),
            "query: hola",
        )
        self.assertEqual(
            format_embedding_input("hola", role="passage", input_format="raw"),
            "hola",
        )

    def test_vllm_client_batches_sorts_and_truncates(self) -> None:
        session = MagicMock()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {
            "data": [
                {"index": 1, "embedding": [2.0] * 4096},
                {"index": 0, "embedding": [float(i + 1) for i in range(4096)]},
            ]
        }
        session.post.return_value = resp

        cfg = EmbeddingConfig(
            base_url="http://localhost:8000/v1",
            model="nvidia/Nemotron-3.5-Embed-8B-BF16",
            dims=1024,
            batch_size=2,
            input_format="prefix",
        )
        client = VLLMEmbeddingClient(config=cfg, session=session)
        vectors = client.embed_texts(["primero", "segundo"], role="passage")

        self.assertEqual(len(vectors), 2)
        self.assertEqual(len(vectors[0]), 1024)
        self.assertEqual(len(vectors[1]), 1024)
        self.assertAlmostEqual(_l2_norm(vectors[0]), 1.0, places=6)
        self.assertAlmostEqual(_l2_norm(vectors[1]), 1.0, places=6)
        # Index 0 had ascending values so element 1 > element 0, whereas index 1 was uniform
        self.assertGreater(vectors[0][1], vectors[0][0])
        self.assertAlmostEqual(vectors[1][0], vectors[1][1], places=6)

    def test_smoke_vllm_verifies_1024d_and_ranking_margin(self) -> None:
        mock_client = MagicMock(spec=VLLMEmbeddingClient)
        q = [1.0] + [0.0] * 1023
        rel = [0.9, math.sqrt(1.0 - 0.81)] + [0.0] * 1022
        unrel = [0.1, math.sqrt(1.0 - 0.01)] + [0.0] * 1022
        mock_client.embed_texts.side_effect = [[q], [rel, unrel]]

        res = run_vllm_smoke(
            base_url="http://127.0.0.1:8000/v1",
            dims=1024,
            input_format="prefix",
            client=mock_client,
        )
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["dims"], 1024)
        self.assertGreater(res["margin"], 0.5)


class ElasticSyncTests(unittest.TestCase):
    def test_mapping_and_template_use_1024_dims(self) -> None:
        mapping = json.loads(DEFAULT_MAPPING_PATH.read_text(encoding="utf-8"))
        template = json.loads(DEFAULT_TEMPLATE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(mapping["properties"]["embedding"]["dims"], 1024)
        self.assertEqual(
            template["template"]["mappings"]["properties"]["embedding"]["dims"],
            1024,
        )

    def test_elastic_config_builds_three_node_failover_urls(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "ES_NODE_1_HOST": "192.168.136.167",
                "ES_NODE_2_HOST": "192.168.136.175",
                "ES_NODE_3_HOST": "192.168.136.209",
                "ES_HTTP_PORT": "9200",
                "ES_SCHEME": "https",
                "ES_INDEX_ARTICLES": "egia-articles-chunks",
            },
            clear=False,
        ):
            cfg = ElasticConfig.from_env()
        self.assertEqual(
            cfg.hosts,
            (
                "https://192.168.136.167:9200",
                "https://192.168.136.175:9200",
                "https://192.168.136.209:9200",
            ),
        )
        self.assertEqual(cfg.index_name, "egia-articles-chunks")

    def test_sync_parquet_skips_existing_and_indexes_new_1024d_chunks(self) -> None:
        df = pl.DataFrame(
            [
                {
                    "article_id": "already_1",
                    "media": "20minutos",
                    "topic": "politica_nacional",
                    "section": "Nacional",
                    "title": "Artículo ya indexado",
                    "url": "https://www.20minutos.es/1.html",
                    "published_at_utc": "2026-11-30T10:00:00+00:00",
                    "source_path": "/tmp/1.md",
                    "body": "## Sec\n\n" + " ".join(["palabra"] * 40),
                },
                {
                    "article_id": "new_2",
                    "media": "rtve",
                    "topic": "economia",
                    "section": "Economía",
                    "title": "Nueva noticia económica",
                    "url": "https://www.rtve.es/2.html",
                    "published_at_utc": "2026-11-30T12:00:00+00:00",
                    "source_path": "/tmp/2.md",
                    "body": "## Datos\n\n" + " ".join(["economía"] * 50),
                },
            ]
        )

        mock_es = MagicMock()
        mock_es.indices.exists.return_value = True
        mock_es.search.return_value = {
            "aggregations": {"existing_articles": {"buckets": [{"key": "already_1"}]}}
        }

        mock_emb = MagicMock(spec=VLLMEmbeddingClient)
        mock_emb.config = EmbeddingConfig(
            model="nvidia/Nemotron-3.5-Embed-8B-BF16",
            model_version="v1",
            dims=1024,
        )
        unit_1024 = [1.0 / math.sqrt(1024)] * 1024
        mock_emb.embed_texts.return_value = [unit_1024]

        captured_actions: list[dict[str, object]] = []

        def _fake_bulk(_client: object, actions: list[dict[str, object]]) -> tuple[int, int]:
            captured_actions.extend(actions)
            return len(actions), 0

        with tempfile.TemporaryDirectory() as tmpdir:
            pq_path = Path(tmpdir) / "articles.parquet"
            df.write_parquet(pq_path)

            with patch("storage.elastic.sync._bulk_index", side_effect=_fake_bulk):
                summary = sync_parquet_to_elasticsearch(
                    parquet_path=pq_path,
                    index_name="egia-articles-chunks",
                    skip_existing=True,
                    es_client=mock_es,
                    embedding_client=mock_emb,
                    ensure_setup=False,
                )

        self.assertEqual(summary["new_articles_processed"], 1)
        self.assertEqual(summary["skipped_existing"], 1)
        self.assertEqual(summary["indexed_chunks"], 1)
        self.assertEqual(summary["failed_chunks"], 0)
        self.assertEqual(len(captured_actions), 1)
        action = captured_actions[0]
        self.assertEqual(action["_id"], "new_2:0:v1")
        source = action["_source"]
        assert isinstance(source, dict)
        self.assertEqual(source["article_id"], "new_2")
        self.assertEqual(len(source["embedding"]), 1024)
        self.assertEqual(source["embedding_model"], "nvidia/Nemotron-3.5-Embed-8B-BF16")

    def test_check_elasticsearch_health_reports_cluster_and_index(self) -> None:
        mock_es = MagicMock()
        mock_es.cluster.health.return_value = {
            "cluster_name": "egia",
            "status": "green",
            "number_of_nodes": 3,
        }
        mock_es.indices.exists.return_value = True
        mock_es.count.return_value = {"count": 42}

        status = check_elasticsearch_health(
            index_name="egia-articles-chunks",
            es_client=mock_es,
        )
        self.assertEqual(status["cluster_name"], "egia")
        self.assertEqual(status["status"], "green")
        self.assertEqual(status["number_of_nodes"], 3)
        self.assertEqual(status["chunk_doc_count"], 42)

    def test_build_es_client_uses_ssl_assert_fingerprint_exclusively(self) -> None:
        fp = "8802A6264FB5C849F64031FCD595533208B70D1ADAEDF42D142AE4EEDDA763C8"
        with patch.dict(
            "os.environ",
            {
                "ES_SSL_ASSERT_FINGERPRINT": fp,
                "ES_CA_CERT_PATH": "/nonexistent/http_ca.crt",
                "ES_VERIFY_TLS": "true",
            },
            clear=False,
        ):
            cfg = ElasticConfig.from_env()
        self.assertEqual(cfg.ssl_assert_fingerprint, fp)

        fake_es_cls = MagicMock()
        fake_es_mod = MagicMock(Elasticsearch=fake_es_cls)
        with patch.dict("sys.modules", {"elasticsearch": fake_es_mod}):
            build_es_client(cfg)
        _, kwargs = fake_es_cls.call_args
        self.assertEqual(kwargs["ssl_assert_fingerprint"], fp)
        self.assertNotIn("verify_certs", kwargs)
        self.assertNotIn("ca_certs", kwargs)

    def test_sync_batches_articles_across_multiple_bulk_calls(self) -> None:
        df = pl.DataFrame(
            [
                {
                    "article_id": f"art_{i}",
                    "media": "rtve",
                    "topic": "economia",
                    "section": "Economía",
                    "title": f"Noticia {i}",
                    "url": f"https://www.rtve.es/{i}.html",
                    "published_at_utc": "2026-11-30T12:00:00+00:00",
                    "source_path": f"/tmp/{i}.md",
                    "body": "## Datos\n\n" + " ".join(["economía"] * 40),
                }
                for i in range(3)
            ]
        )
        mock_es = MagicMock()
        mock_es.indices.exists.return_value = True
        mock_es.search.return_value = {"aggregations": {"existing_articles": {"buckets": []}}}

        mock_emb = MagicMock(spec=VLLMEmbeddingClient)
        mock_emb.config = EmbeddingConfig(dims=1024, model_version="v1")
        unit_1024 = [1.0 / math.sqrt(1024)] * 1024
        mock_emb.embed_texts.return_value = [unit_1024, unit_1024]

        bulk_sizes: list[int] = []

        def _fake_bulk(_client: object, actions: list[dict[str, object]]) -> tuple[int, int]:
            bulk_sizes.append(len(actions))
            return len(actions), 0

        with tempfile.TemporaryDirectory() as tmpdir:
            pq_path = Path(tmpdir) / "articles.parquet"
            df.write_parquet(pq_path)
            with patch("storage.elastic.sync._bulk_index", side_effect=_fake_bulk):
                summary = sync_parquet_to_elasticsearch(
                    parquet_path=pq_path,
                    index_name="egia-articles-chunks",
                    article_batch_size=2,
                    es_client=mock_es,
                    embedding_client=mock_emb,
                    ensure_setup=False,
                )

        self.assertEqual(bulk_sizes, [2, 1])
        self.assertEqual(summary["new_articles_processed"], 3)
        self.assertEqual(summary["indexed_chunks"], 3)


if __name__ == "__main__":
    unittest.main()
