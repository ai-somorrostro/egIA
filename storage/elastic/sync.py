"""Elasticsearch 9.x chunking, Nemotron embedding, and bulk indexing sync for egIA."""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import polars as pl

from rag.chunking import ArticleChunk, chunk_markdown_article
from rag.embeddings import EmbeddingConfig, VLLMEmbeddingClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PARQUET_PATH = PROJECT_ROOT / "ingest" / "files" / "processed" / "articles.parquet"
DEFAULT_ELASTIC_DIR = Path(__file__).resolve().parent
DEFAULT_MAPPING_PATH = DEFAULT_ELASTIC_DIR / "mappings" / "articles_chunks.mapping.json"
DEFAULT_TEMPLATE_PATH = DEFAULT_ELASTIC_DIR / "templates" / "articles_chunks.template.json"
DEFAULT_ILM_PATH = DEFAULT_ELASTIC_DIR / "ilm" / "articles_chunks.ilm.json"
DEFAULT_INDEX_NAME = "egia-articles-chunks"

logger = logging.getLogger("egia.elastic.sync")


@dataclass(frozen=True, slots=True)
class ElasticConfig:
    """Connection and index settings for the 3-node ``egia`` Elasticsearch cluster."""

    hosts: tuple[str, ...] = (
        "https://192.168.136.167:9200",
        "https://192.168.136.175:9200",
        "https://192.168.136.209:9200",
    )
    index_name: str = DEFAULT_INDEX_NAME
    username: str | None = None
    password: str | None = None
    api_key: str | None = None
    ca_cert_path: str | None = None
    ssl_assert_fingerprint: str | None = None
    verify_tls: bool = True
    request_timeout: int = 30

    @classmethod
    def from_env(cls, *, index_name: str | None = None) -> ElasticConfig:
        scheme = (os.getenv("ES_SCHEME") or "https").strip()
        port = (os.getenv("ES_HTTP_PORT") or "9200").strip()
        raw_hosts = os.getenv("ES_HOSTS")
        if raw_hosts:
            hosts = tuple(
                h.strip() if "://" in h else f"{scheme}://{h.strip()}:{port}"
                for h in raw_hosts.split(",")
                if h.strip()
            )
        else:
            node_ips = [
                os.getenv("ES_NODE_1_HOST") or "192.168.136.167",
                os.getenv("ES_NODE_2_HOST") or "192.168.136.175",
                os.getenv("ES_NODE_3_HOST") or "192.168.136.209",
            ]
            hosts = tuple(f"{scheme}://{ip.strip()}:{port}" for ip in node_ips if ip.strip())

        verify_raw = os.getenv("ES_VERIFY_TLS", "true").strip().lower()
        verify_tls = verify_raw not in {"0", "false", "no"}
        resolved_index = (
            index_name
            or os.getenv("ES_INDEX_ARTICLES")
            or DEFAULT_INDEX_NAME
        ).strip()
        return cls(
            hosts=hosts,
            index_name=resolved_index,
            username=os.getenv("ES_USERNAME") or None,
            password=os.getenv("ES_PASSWORD") or None,
            api_key=os.getenv("ES_API_KEY") or None,
            ca_cert_path=os.getenv("ES_CA_CERT_PATH") or None,
            ssl_assert_fingerprint=os.getenv("ES_SSL_ASSERT_FINGERPRINT") or None,
            verify_tls=verify_tls,
        )


def build_es_client(config: ElasticConfig | None = None) -> Any:
    """Create an ``elasticsearch.Elasticsearch`` client configured for multi-node failover."""
    try:
        from elasticsearch import Elasticsearch
    except ImportError as exc:
        raise RuntimeError(
            "Package 'elasticsearch>=9.5.0' is required. Install requirements.txt first."
        ) from exc

    cfg = config or ElasticConfig.from_env()
    kwargs: dict[str, Any] = {
        "hosts": list(cfg.hosts),
        "request_timeout": cfg.request_timeout,
        "retry_on_timeout": True,
        "max_retries": 3,
    }
    if cfg.api_key:
        kwargs["api_key"] = cfg.api_key
    elif cfg.username and cfg.password:
        kwargs["basic_auth"] = (cfg.username, cfg.password)

    if any(h.startswith("https://") for h in cfg.hosts):
        if cfg.ssl_assert_fingerprint:
            # elasticsearch-py forbids combining ssl_assert_fingerprint with verify_certs/ca_certs
            kwargs["ssl_assert_fingerprint"] = cfg.ssl_assert_fingerprint
        else:
            kwargs["verify_certs"] = cfg.verify_tls
            if cfg.ca_cert_path and cfg.verify_tls:
                kwargs["ca_certs"] = cfg.ca_cert_path

    return Elasticsearch(**kwargs)


def _format_published_at(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    text = str(value).strip()
    return text or None


def _load_json_with_dims(path: Path, dims: int) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if "template" in payload:
        emb = payload["template"].get("mappings", {}).get("properties", {}).get("embedding")
    else:
        emb = payload.get("properties", {}).get("embedding")
    if isinstance(emb, dict):
        emb["dims"] = dims
    return payload


def ensure_index_setup(
    client: Any,
    *,
    index_name: str = DEFAULT_INDEX_NAME,
    dims: int = 1024,
    ilm_path: Path = DEFAULT_ILM_PATH,
    template_path: Path = DEFAULT_TEMPLATE_PATH,
    mapping_path: Path = DEFAULT_MAPPING_PATH,
) -> None:
    """Idempotently ensure ILM policy, index template, and target index exist."""
    if ilm_path.exists():
        try:
            ilm_body = json.loads(ilm_path.read_text(encoding="utf-8"))
            client.ilm.put_lifecycle(name="egia-articles-chunks-policy", body=ilm_body)
        except Exception as exc:
            logger.warning("Skipping ILM lifecycle setup (%s): %s", ilm_path.name, exc)

    if template_path.exists():
        try:
            tpl_body = _load_json_with_dims(template_path, dims)
            client.indices.put_index_template(
                name="egia-articles-chunks-template",
                body=tpl_body,
            )
        except Exception as exc:
            logger.warning("Skipping index template setup (%s): %s", template_path.name, exc)

    exists = client.indices.exists(index=index_name)
    if not exists:
        mapping_body = _load_json_with_dims(mapping_path, dims)
        client.indices.create(index=index_name, mappings=mapping_body)


def fetch_existing_article_ids(
    client: Any,
    *,
    index_name: str,
    article_ids: Sequence[str],
    batch_size: int = 500,
) -> set[str]:
    """Return the subset of ``article_ids`` already indexed in Elasticsearch."""
    if not article_ids or not client.indices.exists(index=index_name):
        return set()

    existing: set[str] = set()
    unique_ids = list(dict.fromkeys(aid for aid in article_ids if aid))
    for start in range(0, len(unique_ids), batch_size):
        batch = unique_ids[start : start + batch_size]
        resp = client.search(
            index=index_name,
            size=0,
            query={"terms": {"article_id": batch}},
            aggs={
                "existing_articles": {
                    "terms": {"field": "article_id", "size": len(batch)}
                }
            },
        )
        buckets = (
            resp.get("aggregations", {})
            .get("existing_articles", {})
            .get("buckets", [])
        )
        for bucket in buckets:
            key = bucket.get("key")
            if key:
                existing.add(str(key))
    return existing


def build_chunk_documents(
    row: dict[str, Any],
    chunks: Sequence[ArticleChunk],
    vectors: Sequence[Sequence[float]],
    *,
    index_name: str,
    embedding_model: str,
    embedding_version: str,
    indexed_at: str | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic Elasticsearch bulk action documents for one article's chunks."""
    if len(chunks) != len(vectors):
        raise ValueError(
            f"Chunk/vector count mismatch for article {row.get('article_id')}: "
            f"{len(chunks)} != {len(vectors)}"
        )

    timestamp = indexed_at or datetime.now(timezone.utc).isoformat()
    published_at = _format_published_at(row.get("published_at_utc"))
    article_id = str(row["article_id"])

    actions: list[dict[str, Any]] = []
    for chunk, vector in zip(chunks, vectors):
        doc_id = f"{article_id}:{chunk.chunk_index}:{embedding_version}"
        actions.append(
            {
                "_op_type": "index",
                "_index": index_name,
                "_id": doc_id,
                "_source": {
                    "article_id": article_id,
                    "chunk_id": chunk.chunk_id,
                    "chunk_index": chunk.chunk_index,
                    "media": str(row.get("media") or ""),
                    "topic": str(row.get("topic") or ""),
                    "section": row.get("section") or None,
                    "title": str(row.get("title") or ""),
                    "url": str(row.get("url") or ""),
                    "published_at": published_at,
                    "source_path": str(row.get("source_path") or ""),
                    "chunk_text": chunk.chunk_text,
                    "word_count": chunk.word_count,
                    "char_count": chunk.char_count,
                    "embedding_model": embedding_model,
                    "embedding_version": embedding_version,
                    "indexed_at": timestamp,
                    "embedding": list(vector),
                },
            }
        )
    return actions


def _bulk_index(client: Any, actions: list[dict[str, Any]]) -> tuple[int, int]:
    from elasticsearch import helpers

    success, errors = helpers.bulk(
        client,
        actions,
        chunk_size=200,
        raise_on_error=False,
        stats_only=False,
    )
    failed = len(errors) if isinstance(errors, list) else int(errors)
    return int(success), failed


def check_elasticsearch_health(
    *,
    index_name: str | None = None,
    es_client: Any | None = None,
) -> dict[str, Any]:
    """Check Elasticsearch cluster health and target index readiness without leaking secrets."""
    cfg = ElasticConfig.from_env(index_name=index_name)
    client = es_client or build_es_client(cfg)
    health = dict(client.cluster.health())
    index_exists = bool(client.indices.exists(index=cfg.index_name))
    doc_count = (
        int(client.count(index=cfg.index_name).get("count", 0))
        if index_exists
        else 0
    )
    return {
        "hosts": list(cfg.hosts),
        "cluster_name": health.get("cluster_name"),
        "status": health.get("status"),
        "number_of_nodes": health.get("number_of_nodes"),
        "index_name": cfg.index_name,
        "index_exists": index_exists,
        "chunk_doc_count": doc_count,
    }


def sync_parquet_to_elasticsearch(
    *,
    parquet_path: Path = DEFAULT_PARQUET_PATH,
    index_name: str | None = None,
    skip_existing: bool = True,
    max_articles: int | None = None,
    article_batch_size: int = 100,
    max_chunk_words: int = 300,
    overlap_words: int = 45,
    es_client: Any | None = None,
    embedding_client: VLLMEmbeddingClient | None = None,
    ensure_setup: bool = True,
) -> dict[str, Any]:
    """Chunk articles from Parquet, embed via vLLM (1024d), and bulk-index into Elasticsearch."""
    t0 = time.monotonic()
    if not parquet_path.exists():
        raise FileNotFoundError(f"Polars Parquet dataset not found: {parquet_path}")

    es_cfg = ElasticConfig.from_env(index_name=index_name)
    emb_client = embedding_client or VLLMEmbeddingClient(EmbeddingConfig.from_env())
    emb_cfg = emb_client.config
    client = es_client or build_es_client(es_cfg)

    if ensure_setup:
        ensure_index_setup(client, index_name=es_cfg.index_name, dims=emb_cfg.dims)

    df = pl.read_parquet(parquet_path)
    if df.is_empty():
        return {
            "index_name": es_cfg.index_name,
            "new_articles_processed": 0,
            "skipped_existing": 0,
            "indexed_chunks": 0,
            "failed_chunks": 0,
            "duration_ms": int((time.monotonic() - t0) * 1000),
        }

    article_ids = [str(aid) for aid in df["article_id"].to_list()]
    existing_ids = (
        fetch_existing_article_ids(
            client, index_name=es_cfg.index_name, article_ids=article_ids
        )
        if skip_existing
        else set()
    )

    columns = [
        col
        for col in (
            "article_id",
            "media",
            "topic",
            "section",
            "title",
            "url",
            "published_at_utc",
            "source_path",
            "body",
        )
        if col in df.columns
    ]

    pending_articles: list[tuple[dict[str, Any], list[ArticleChunk]]] = []
    skipped_existing = 0
    for row in df.select(columns).iter_rows(named=True):
        if max_articles is not None and len(pending_articles) >= max_articles:
            break
        aid = str(row["article_id"])
        if aid in existing_ids:
            skipped_existing += 1
            continue
        chunks = chunk_markdown_article(
            aid,
            str(row.get("body") or ""),
            title=str(row.get("title") or ""),
            max_words=max_chunk_words,
            overlap_words=overlap_words,
        )
        if chunks:
            pending_articles.append((row, chunks))

    if not pending_articles:
        return {
            "index_name": es_cfg.index_name,
            "new_articles_processed": 0,
            "skipped_existing": skipped_existing,
            "indexed_chunks": 0,
            "failed_chunks": 0,
            "duration_ms": int((time.monotonic() - t0) * 1000),
        }

    step = max(1, article_batch_size)
    total_indexed = 0
    total_failed = 0
    indexed_at = datetime.now(timezone.utc).isoformat()

    for start in range(0, len(pending_articles), step):
        batch = pending_articles[start : start + step]
        batch_texts = [
            chunk.embedding_text
            for _, chunks in batch
            for chunk in chunks
        ]
        batch_vectors = emb_client.embed_texts(batch_texts, role="passage")

        actions: list[dict[str, Any]] = []
        offset = 0
        for row, chunks in batch:
            count = len(chunks)
            chunk_vectors = batch_vectors[offset : offset + count]
            offset += count
            actions.extend(
                build_chunk_documents(
                    row,
                    chunks,
                    chunk_vectors,
                    index_name=es_cfg.index_name,
                    embedding_model=emb_cfg.model,
                    embedding_version=emb_cfg.model_version,
                    indexed_at=indexed_at,
                )
            )

        indexed_chunks, failed_chunks = _bulk_index(client, actions)
        total_indexed += indexed_chunks
        total_failed += failed_chunks
        logger.info(
            "Elasticsearch sync progress: %d/%d articles (%d chunks indexed, %d failed)",
            min(start + len(batch), len(pending_articles)),
            len(pending_articles),
            total_indexed,
            total_failed,
        )
        if failed_chunks > 0:
            raise RuntimeError(
                f"Elasticsearch bulk indexing reported {failed_chunks} failed chunk(s)"
            )

    return {
        "index_name": es_cfg.index_name,
        "new_articles_processed": len(pending_articles),
        "skipped_existing": skipped_existing,
        "indexed_chunks": total_indexed,
        "failed_chunks": total_failed,
        "duration_ms": int((time.monotonic() - t0) * 1000),
    }


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(
        description="Sync Polars Parquet articles to Elasticsearch using vLLM Nemotron 1024d embeddings."
    )
    parser.add_argument("--parquet", type=Path, default=DEFAULT_PARQUET_PATH)
    parser.add_argument("--index", default=None)
    parser.add_argument("--no-skip-existing", action="store_true")
    parser.add_argument("--limit", type=int, default=None, help="Optional max new articles to index.")
    parser.add_argument("--max-chunk-words", type=int, default=300)
    parser.add_argument("--overlap-words", type=int, default=45)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check Elasticsearch cluster health and index status without indexing.",
    )
    args = parser.parse_args(argv)

    if args.check:
        status = check_elasticsearch_health(index_name=args.index)
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0

    summary = sync_parquet_to_elasticsearch(
        parquet_path=args.parquet,
        index_name=args.index,
        skip_existing=not args.no_skip_existing,
        max_articles=args.limit,
        max_chunk_words=args.max_chunk_words,
        overlap_words=args.overlap_words,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
