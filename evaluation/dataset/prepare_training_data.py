"""Materialize production-style passages and candidate triplets for the 100-article sample."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from evaluation.dataset.phase1_review import check_review
from evaluation.dataset.postgres_candidates import verify_inventory
from pipeline.processing.clean_markdown import _split_frontmatter, clean_markdown_body
from rag.chunking import chunk_markdown_article

POSTGRES_CONTAINER = "egia-ingest-pipeline-scheduler-1"
REVIEWER = "assistant (AI candidate; not human-confirmed)"

REMOTE_EXPORT = """
import json
import sys
import psycopg
from storage.postgres.db import PostgresConfig

request = json.load(sys.stdin)
article_ids = request["article_ids"]
kwargs = PostgresConfig.from_env().connect_kwargs()
kwargs.update(
    connect_timeout=10,
    autocommit=True,
    options="-c default_transaction_read_only=on -c statement_timeout=60000",
)
with psycopg.connect(**kwargs) as conn:
    with conn.transaction():
        with conn.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            cursor.execute("SHOW transaction_read_only")
            if cursor.fetchone() != ("on",):
                raise RuntimeError("PostgreSQL transaction is not read-only")
            cursor.execute("SELECT transaction_timestamp()")
            observed_at = cursor.fetchone()[0].isoformat()
            cursor.execute(
                '''
                SELECT a.article_id, a.title, a.description, a.body, a.url, m.slug,
                    encode(sha256(convert_to(a.body, 'UTF8')), 'hex'),
                    encode(sha256(convert_to(
                        jsonb_build_array(a.title, a.description, a.body, a.url)::text,
                        'UTF8')), 'hex')
                FROM articles a
                JOIN media_sources m ON m.media_id = a.media_id
                WHERE a.article_id = ANY(%s)
                ORDER BY a.article_id
                ''',
                (article_ids,),
            )
            rows = [
                {
                    "article_id": row[0],
                    "title": row[1],
                    "description": row[2],
                    "body": row[3],
                    "url": row[4],
                    "media": row[5],
                    "body_sha256": row[6],
                    "content_sha256": row[7],
                }
                for row in cursor.fetchall()
            ]
json.dump(
    {"observed_at_utc": observed_at, "articles": rows},
    sys.stdout,
    ensure_ascii=False,
)
"""


def export_source_articles(article_ids: list[str]) -> dict[str, Any]:
    request = json.dumps({"article_ids": article_ids}, ensure_ascii=False).encode("utf-8")
    result = subprocess.run(
        [
            "sudo",
            "-A",
            "docker",
            "exec",
            "-i",
            POSTGRES_CONTAINER,
            "python",
            "-c",
            REMOTE_EXPORT,
        ],
        input=request,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace")[-1000:]
        raise RuntimeError(f"Read-only PostgreSQL export failed: {detail}")
    response = json.loads(result.stdout)
    if not isinstance(response, dict) or not isinstance(response.get("articles"), list):
        raise ValueError("PostgreSQL export returned an invalid response")
    return response


def materialize_passages(
    inventory: dict[str, Any],
    review: dict[str, Any],
    source_articles: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    verify_inventory(inventory)
    review_result = check_review(inventory, review)
    if not review_result["metadata_checks_passed"]:
        raise ValueError("Candidate metadata review still has blockers")

    inventory_articles = {row["article_id"]: row for row in inventory["articles"]}
    review_articles = {row["article_id"]: row for row in review["articles"]}
    expected_ids = {
        article_id
        for article_id, row in review_articles.items()
        if row["partition"] in {"train", "validation"}
    }
    source_by_id = {row.get("article_id"): row for row in source_articles}
    if len(source_by_id) != len(source_articles) or set(source_by_id) != expected_ids:
        raise ValueError("PostgreSQL export must contain each train/validation article exactly once")

    passages: list[dict[str, Any]] = []
    titles: dict[str, dict[str, Any]] = {}
    for article_id in sorted(expected_ids):
        source = source_by_id[article_id]
        expected = inventory_articles[article_id]
        if (
            source.get("content_sha256") != expected["content_sha256"]
            or source.get("body_sha256") != expected["body_sha256"]
        ):
            raise ValueError(f"Article changed since the frozen inventory: {article_id}")
        title = source.get("title")
        body = source.get("body")
        media = source.get("media")
        if not isinstance(title, str) or not title.strip():
            raise ValueError(f"Article title is missing: {article_id}")
        if not isinstance(body, str) or not body.strip():
            raise ValueError(f"Article body is missing: {article_id}")
        if not isinstance(media, str) or not media.strip():
            raise ValueError(f"Article media is missing: {article_id}")

        _, body_without_frontmatter = _split_frontmatter(body)
        cleaned_body = clean_markdown_body(
            body_without_frontmatter,
            media=media,
            title=title,
        )
        chunks = chunk_markdown_article(article_id, cleaned_body, title=title)
        if not chunks:
            raise ValueError(f"Production preprocessing produced no passage: {article_id}")

        review_row = review_articles[article_id]
        titles[article_id] = {
            "title": title,
            "event_id": review_row["event_id"],
            "partition": review_row["partition"],
        }
        for chunk in chunks:
            text = chunk.embedding_text
            passages.append({
                "chunk_id": chunk.chunk_id,
                "article_id": article_id,
                "chunk_index": chunk.chunk_index,
                "partition": review_row["partition"],
                "event_id": review_row["event_id"],
                "text": text,
                "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "word_count": chunk.word_count,
            })
    return passages, titles


def build_triplets(
    annotations: dict[str, Any],
    review: dict[str, Any],
    passages: list[dict[str, Any]],
    titles: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    review_by_id = {row["article_id"]: row for row in review["articles"]}
    first_passage: dict[str, dict[str, Any]] = {}
    for passage in passages:
        first_passage.setdefault(passage["article_id"], passage)

    negative_pools = annotations.get("triplet_negative_pools")
    if not isinstance(negative_pools, dict):
        raise ValueError("Triplet negative pools are required")
    pairs: list[dict[str, Any]] = []
    for group in annotations["event_groups"]:
        event_id = group["event_id"]
        partition = group.get("partition")
        ids = group["article_ids"]
        if partition == "test":
            continue
        if partition not in {"train", "validation"}:
            raise ValueError(f"Event group has no train/validation partition: {event_id}")
        pool = negative_pools.get(partition)
        if not isinstance(pool, dict) or not isinstance(pool.get("article_ids"), list):
            raise ValueError(f"Missing negative pool for partition: {partition}")
        negative_evidence = pool.get("evidence")
        if not isinstance(negative_evidence, str) or not negative_evidence.strip():
            raise ValueError(f"Negative evidence is missing for partition: {partition}")

        for query_id in ids:
            query = review_by_id[query_id]
            if query["partition"] != partition or query["event_id"] != event_id:
                raise ValueError(f"Query metadata differs from event group: {query_id}")
            query_title = titles[query_id]["title"]
            for positive_id in ids:
                if positive_id == query_id:
                    continue
                positive = first_passage.get(positive_id)
                if positive is None:
                    raise ValueError(f"Positive passage missing: {positive_id}")
                for negative_id in pool["article_ids"]:
                    negative = first_passage.get(negative_id)
                    negative_review = review_by_id.get(negative_id)
                    if negative is None or negative_review is None:
                        raise ValueError(f"Negative passage missing: {negative_id}")
                    if (
                        negative_review["partition"] != partition
                        or negative["partition"] != partition
                        or negative_review["event_id"] == event_id
                    ):
                        raise ValueError(f"Negative does not match query partition/event: {negative_id}")
                    negative_title = titles[negative_id]["title"]
                    pairs.append({
                        "query_id": query_id,
                        "query_article_id": query_id,
                        "query_text": query_title,
                        "event_id": event_id,
                        "positive_article_id": positive_id,
                        "positive_passage_chunk_id": positive["chunk_id"],
                        "negative_article_id": negative_id,
                        "negative_passage_chunk_id": negative["chunk_id"],
                        "partition": partition,
                        "positive_evidence": group["evidence"],
                        "negative_evidence": (
                            f"{negative_evidence} Consulta: «{query_title}». "
                            f"Negativo candidato: «{negative_title}». "
                            "La distinción se basa en los titulares y leads de la muestra; "
                            "requiere confirmación humana."
                        ),
                        "reviewer": REVIEWER,
                        "label_status": "assistant_candidate_not_human_confirmed",
                    })

    return {
        "schema_version": 1,
        "inventory_records_sha256": annotations["inventory_records_sha256"],
        "status": "candidate_only_not_training_ready",
        "training_ready": False,
        "pairs": pairs,
        "counts_by_partition": {
            partition: sum(row["partition"] == partition for row in pairs)
            for partition in ("train", "validation")
        },
        "limitations": [
            "Triplets are AI-reviewed candidates, not human-approved labels.",
            "Each triplet uses the first production-style chunk from its positive and negative articles.",
            "Negative pools are cross-topic distractors and may be too easy for useful fine-tuning.",
            "Validation uses few candidate events and is not a reliable evaluation.",
            "No prospective independent test cohort is available yet.",
        ],
    }


def _write_new_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--passages-output", type=Path, required=True)
    parser.add_argument("--pairs-output", type=Path, required=True)
    args = parser.parse_args()
    if args.passages_output.exists() or args.pairs_output.exists():
        raise FileExistsError("Refusing to overwrite an existing training-data artifact")

    inventory = json.loads(args.inventory.read_text(encoding="utf-8"))
    review = json.loads(args.review.read_text(encoding="utf-8"))
    annotations = json.loads(args.annotations.read_text(encoding="utf-8"))
    if annotations.get("inventory_records_sha256") != inventory.get("records_sha256"):
        raise ValueError("Annotations do not match the candidate inventory")
    active_ids = [
        row["article_id"]
        for row in review["articles"]
        if row["partition"] in {"train", "validation"}
    ]
    exported = export_source_articles(active_ids)
    passages, titles = materialize_passages(inventory, review, exported["articles"])
    pairs = build_triplets(annotations, review, passages, titles)
    passage_data = {
        "schema_version": 1,
        "inventory_records_sha256": inventory["records_sha256"],
        "source_observed_at_utc": exported["observed_at_utc"],
        "preprocessing": {
            "cleaner": "pipeline.processing.clean_markdown.clean_markdown_body",
            "chunker": "rag.chunking.chunk_markdown_article",
            "max_words": 300,
            "overlap_words": 45,
            "production_embedding_text": True,
            "input_role": "passage",
        },
        "passages": passages,
    }
    _write_new_json(args.passages_output, passage_data)
    _write_new_json(args.pairs_output, pairs)
    print(json.dumps({
        "articles": len(titles),
        "passages": len(passages),
        "triplets": len(pairs["pairs"]),
        "triplets_by_partition": pairs["counts_by_partition"],
        "training_ready": False,
        "passages_output": str(args.passages_output),
        "pairs_output": str(args.pairs_output),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
