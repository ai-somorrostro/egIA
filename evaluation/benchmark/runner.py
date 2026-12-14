"""Run the pinned embeddings candidates sequentially and write auditable results."""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import os
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from evaluation.benchmark.config import (
    CACHE_ROOT,
    HF_HOME,
    MODEL_SPECS,
    harrier_environment,
)
from evaluation.benchmark.metrics import (
    date_coverage,
    query_quality_metrics,
    ranking_metrics_by_review_status,
)
from evaluation.benchmark.ranking import rank_candidates
from evaluation.benchmark.retrieval import (
    calibrate_threshold,
    filter_candidates,
    score_articles,
)
from evaluation.dataset.annotations import (
    validate_annotations,
    validate_query_coverage,
)
from evaluation.dataset.preprocessing import clean_markdown

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = PROJECT_ROOT / "evaluation/dataset"
MODEL_ORDER = ("nomic", "f2llm", "nemotron", "harrier")
COMMON_CHUNK_TOKENS = 480


def _read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def parse_worker_response(line: str, model: str) -> dict[str, Any]:
    response = json.loads(line)
    if "error" in response:
        raise RuntimeError(f"{model} worker error: {response['error']}")
    return response


def _validate_ai_judgment_matrix(
    matrix: object,
    *,
    snapshot_id: str,
    query_ids: list[str],
    article_ids: list[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not isinstance(matrix, dict) or matrix.get("dataset") != "AI-only":
        raise ValueError("Benchmark requires the AI-only judgment matrix")
    if matrix.get("snapshot_id") != snapshot_id:
        raise ValueError("AI-only judgment matrix snapshot does not match the corpus")
    expected_pairs = {
        (query_id, article_id)
        for query_id in query_ids
        for article_id in article_ids
    }
    judgments = matrix.get("judgments")
    if not isinstance(judgments, list) or not all(
        isinstance(judgment, dict) for judgment in judgments
    ):
        raise ValueError("AI-only judgment matrix judgments must be a list of objects")
    actual_pairs = {
        (judgment.get("query_id"), judgment.get("article_id"))
        for judgment in judgments
    }
    if len(actual_pairs) != len(judgments) or actual_pairs != expected_pairs:
        raise ValueError(
            "AI-only judgment matrix must contain exactly one entry for every "
            "eligible query-article pair"
        )
    if any(
        not isinstance(judgment.get("review_status"), str)
        or judgment["review_status"] not in {"ai_reviewed", "unreviewed"}
        for judgment in judgments
    ):
        raise ValueError("AI-only judgment matrix must not contain human judgments")

    pair_count = len(expected_pairs)
    reviewed_count = sum(
        judgment["review_status"] == "ai_reviewed" for judgment in judgments
    )
    expected_status = "complete" if reviewed_count == pair_count else "partial"
    expected_coverage = reviewed_count / pair_count if pair_count else 0.0
    if (
        not isinstance(matrix.get("pair_count"), int)
        or isinstance(matrix.get("pair_count"), bool)
        or matrix["pair_count"] != pair_count
    ):
        raise ValueError("AI-only judgment matrix pair_count is inconsistent")
    if (
        not isinstance(matrix.get("reviewed_pair_count"), int)
        or isinstance(matrix.get("reviewed_pair_count"), bool)
        or matrix["reviewed_pair_count"] != reviewed_count
    ):
        raise ValueError("AI-only judgment matrix reviewed_pair_count is inconsistent")
    if matrix.get("status") != expected_status:
        raise ValueError("AI-only judgment matrix status is inconsistent")
    coverage = matrix.get("coverage")
    if (
        not isinstance(coverage, (float, int))
        or isinstance(coverage, bool)
        or not math.isclose(coverage, expected_coverage, rel_tol=0.0, abs_tol=1e-12)
    ):
        raise ValueError("AI-only judgment matrix coverage is inconsistent")
    provenance = matrix.get("provenance")
    if not isinstance(provenance, dict):
        raise ValueError("AI-only judgment matrix provenance must be an object")
    if any(
        not isinstance(provenance.get(field), str) or not provenance[field].strip()
        for field in (
            "assistant",
            "model_version",
            "prompt_version",
            "prompt_sha256",
            "snapshot_id",
            "runtime_version",
            "generation_settings",
            "response_schema_version",
        )
    ):
        raise ValueError("AI-only judgment matrix provenance is incomplete")
    if provenance["snapshot_id"] != snapshot_id:
        raise ValueError("AI-only judgment matrix provenance snapshot is inconsistent")

    return judgments, {
        "dataset": "AI-only",
        "status": expected_status,
        "pair_count": pair_count,
        "reviewed_pair_count": reviewed_count,
        "coverage": expected_coverage,
        "provenance": provenance,
    }


def _validate_ai_judgment_evidence(
    judgments: list[dict[str, Any]],
    *,
    articles: dict[str, dict[str, object]],
    queries: list[dict[str, Any]],
    matrix_provenance: dict[str, Any],
) -> None:
    queries_by_id = {query["query_id"]: query for query in queries}
    provenance_fields = (
        "assistant",
        "model_version",
        "prompt_version",
        "prompt_sha256",
        "snapshot_id",
        "runtime_version",
        "generation_settings",
        "response_schema_version",
    )
    for judgment in judgments:
        if judgment["review_status"] != "ai_reviewed":
            continue
        article = articles[judgment["article_id"]]
        query = queries_by_id[judgment["query_id"]]
        review_provenance = judgment.get("review_provenance")
        if not isinstance(review_provenance, dict):
            raise ValueError("AI-reviewed judgment has no provenance object")
        if any(
            review_provenance.get(field) != matrix_provenance.get(field)
            for field in provenance_fields
        ):
            raise ValueError("AI-reviewed judgment provenance is inconsistent")
        if review_provenance.get("article_sha256") != article["sha256"]:
            raise ValueError("AI-reviewed judgment article hash is inconsistent")
        query_hash = hashlib.sha256(
            json.dumps(
                {
                    "text": query["text"],
                    "relevance_rubric": query["relevance_rubric"],
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        if review_provenance.get("query_sha256") != query_hash:
            raise ValueError("AI-reviewed judgment query hash is inconsistent")

        evidence = judgment.get("evidence")
        if not isinstance(evidence, list):
            raise ValueError("AI-reviewed judgment evidence must be a list")
        if judgment["relevance"] == 1 and not evidence:
            raise ValueError("Relevant AI-reviewed judgment requires evidence")
        if judgment["relevance"] == 0 and evidence:
            raise ValueError("Non-relevant AI-reviewed judgment must have no evidence")
        article_text = article["text"]
        if not isinstance(article_text, str):
            raise ValueError("Article text must be available to verify evidence")
        for index, item in enumerate(evidence):
            if not isinstance(item, dict):
                raise ValueError(f"AI-reviewed evidence[{index}] must be an object")
            excerpt = item.get("excerpt")
            rationale = item.get("rationale")
            if not isinstance(excerpt, str) or not excerpt.strip():
                raise ValueError(f"AI-reviewed evidence[{index}] excerpt is empty")
            if excerpt not in article_text:
                raise ValueError(
                    f"AI-reviewed evidence[{index}] is not verbatim article text"
                )
            if not isinstance(rationale, str) or not rationale.strip():
                raise ValueError(f"AI-reviewed evidence[{index}] rationale is empty")


def load_benchmark_data() -> dict[str, Any]:
    snapshot = _read_json(DATASET_DIR / "corpus-snapshot.json")
    events = _read_json(DATASET_DIR / "events.json")
    queries = _read_json(DATASET_DIR / "queries.json")
    approaches = _read_json(DATASET_DIR / "approaches.json")
    articles: dict[str, dict[str, object]] = {}
    data_root = PROJECT_ROOT / "data"
    for record in snapshot["articles"]:
        article_id = record["id"]
        source_paths = record["source_paths"]
        if not source_paths:
            raise ValueError(f"Article has no source path: {article_id}")
        source = (data_root / source_paths[0]).resolve()
        try:
            source.relative_to(data_root.resolve())
        except ValueError as error:
            raise ValueError(f"Article source escapes the corpus: {source}") from error
        if not source.is_file():
            raise FileNotFoundError(f"Snapshot source file missing: {source}")
        source_bytes = source.read_bytes()
        if hashlib.sha256(source_bytes).hexdigest() != record["sha256"]:
            raise ValueError(f"Source content differs from snapshot: {source}")
        markdown = source_bytes.decode("utf-8")
        articles[article_id] = {
            **record,
            "text": clean_markdown(markdown),
        }

    judgments, judgment_matrix = _validate_ai_judgment_matrix(
        _read_json(DATASET_DIR / "judgments-ai.json"),
        snapshot_id=snapshot["snapshot_id"],
        query_ids=[query["query_id"] for query in queries],
        article_ids=list(articles),
    )
    events_by_id = {event["event_id"]: event for event in events}
    validate_annotations(
        events=events,
        queries=queries,
        approaches=approaches,
        judgments=judgments,
        article_ids=list(articles),
    )
    _validate_ai_judgment_evidence(
        judgments,
        articles=articles,
        queries=queries,
        matrix_provenance=judgment_matrix["provenance"],
    )
    query_coverage = validate_query_coverage(events=events, queries=queries)
    query_partitions = {
        query["query_id"]: events_by_id[query["event_id"]]["partition"]
        for query in queries
    }
    return {
        "snapshot_id": snapshot["snapshot_id"],
        "articles": articles,
        "eligible_article_ids": set(articles),
        "events": events,
        "queries": queries,
        "query_coverage": query_coverage,
        "judgments": judgments,
        "judgment_matrix": judgment_matrix,
        "query_partitions": query_partitions,
    }


def calibration_smoke_data(data: dict[str, Any]) -> dict[str, Any]:
    """Build a tiny calibration-only run without consulting evaluation labels."""
    calibration_query_ids = {
        query_id
        for query_id, partition in data["query_partitions"].items()
        if partition == "calibration"
    }
    relevant_ids = {
        row["article_id"]
        for row in data["judgments"]
        if row.get("query_id") in calibration_query_ids
        and row.get("relevance") == 1
        and row.get("review_status") in {"human_reviewed", "ai_reviewed"}
    }
    negative_ids = sorted(
        {
            row["article_id"]
            for row in data["judgments"]
            if row.get("query_id") in calibration_query_ids
            and row.get("relevance") == 0
            and row.get("review_status") in {"human_reviewed", "ai_reviewed"}
        }
    )
    selected_ids = relevant_ids | set(negative_ids[:8])
    if not relevant_ids or not selected_ids:
        raise ValueError("Calibration smoke sample needs reviewed positive and negative articles")
    return {
        **data,
        "articles": {
            article_id: data["articles"][article_id]
            for article_id in sorted(selected_ids)
        },
        "queries": [
            query
            for query in data["queries"]
            if query["query_id"] in calibration_query_ids
        ],
        "judgments": [
            row
            for row in data["judgments"]
            if row.get("query_id") in calibration_query_ids
            and row.get("article_id") in selected_ids
        ],
        "query_partitions": {
            query_id: partition
            for query_id, partition in data["query_partitions"].items()
            if query_id in calibration_query_ids
        },
        "sample": {
            "kind": "calibration-only smoke sample",
            "article_count": len(selected_ids),
            "selection": "reviewed calibration positives and first eight reviewed negatives",
        },
    }


def _ranking_phase_metrics(
    similarity_ranked: dict[str, list[dict[str, object]]],
    candidates_before: dict[str, list[dict[str, object]]],
    final_rankings: dict[str, list[dict[str, object]]],
    judgments: list[dict[str, object]],
    article_count: int,
    query_partitions: dict[str, str],
) -> dict[str, object]:
    evaluation_query_ids = {
        query_id
        for query_id, partition in query_partitions.items()
        if partition == "evaluation"
    }

    def ids_by_query(
        rankings: dict[str, list[dict[str, object]]],
    ) -> dict[str, list[str]]:
        return {
            query_id: [str(item["article_id"]) for item in ranked]
            for query_id, ranked in rankings.items()
            if query_id in evaluation_query_ids
        }

    evaluation_judgments = [
        judgment
        for judgment in judgments
        if judgment.get("query_id") in evaluation_query_ids
    ]
    evaluation_partitions = {
        query_id: query_partitions[query_id]
        for query_id in evaluation_query_ids
    }
    return {
        "similarity_ranked_all": ranking_metrics_by_review_status(
            ids_by_query(similarity_ranked),
            evaluation_judgments,
            article_count,
            evaluation_partitions,
        ),
        "before_reranking": ranking_metrics_by_review_status(
            ids_by_query(candidates_before),
            evaluation_judgments,
            article_count,
            evaluation_partitions,
        ),
        "after_reranking": ranking_metrics_by_review_status(
            ids_by_query(final_rankings),
            evaluation_judgments,
            article_count,
            evaluation_partitions,
        ),
    }


def _ranked_article_details(
    rankings: list[dict[str, object]],
    articles: dict[str, dict[str, object]],
) -> list[dict[str, object]]:
    detailed: list[dict[str, object]] = []
    for position, item in enumerate(rankings, start=1):
        article_id = str(item["article_id"])
        article = articles[article_id]
        dates = article.get("dates", {})
        editorial_date = dates.get("editorial") if isinstance(dates, dict) else None
        detailed.append(
            {
                **item,
                "rank": position,
                "source_paths": article.get("source_paths", []),
                "sources": article.get("sources", []),
                "editorial_date": editorial_date,
            }
        )
    return detailed


def _review_provenance_summary(
    judgments: list[dict[str, object]],
) -> dict[str, object]:
    statuses = ("human_reviewed", "ai_reviewed", "unreviewed")
    counts = {
        status: {"judgment_count": 0, "with_provenance": 0, "without_provenance": 0}
        for status in statuses
    }
    ai_runs: dict[tuple[str, ...], int] = {}
    provenance_fields = (
        "assistant",
        "model_version",
        "prompt_version",
        "prompt_sha256",
        "snapshot_id",
    )
    for judgment in judgments:
        status = judgment.get("review_status")
        if status not in counts:
            continue
        count = counts[str(status)]
        count["judgment_count"] += 1
        provenance = judgment.get("review_provenance")
        if not isinstance(provenance, dict):
            count["without_provenance"] += 1
            continue
        count["with_provenance"] += 1
        if status == "ai_reviewed":
            key = tuple(str(provenance.get(field, "")) for field in provenance_fields)
            ai_runs[key] = ai_runs.get(key, 0) + 1

    return {
        "counts_by_review_status": counts,
        "ai_review_runs": [
            {
                **dict(zip(provenance_fields, key)),
                "judgment_count": count,
            }
            for key, count in sorted(ai_runs.items())
        ],
    }


class GpuMonitor:
    def __init__(self) -> None:
        self.baseline_mib: int | None = None
        self.peak_mib: int | None = None
        self.max_utilization_percent: int | None = None
        self.error: str | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)

    @staticmethod
    def _query() -> tuple[int, int]:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        memory, utilization = result.stdout.splitlines()[0].split(",")
        return int(memory.strip()), int(utilization.strip())

    def _sample(self) -> None:
        while not self._stop.is_set():
            try:
                used, utilization = self._query()
                if self.baseline_mib is None:
                    self.baseline_mib = used
                self.peak_mib = max(used, self.peak_mib or 0)
                self.max_utilization_percent = max(
                    utilization, self.max_utilization_percent or 0
                )
            except (OSError, subprocess.SubprocessError, ValueError) as error:
                self.error = f"{type(error).__name__}: {error}"
                return
            self._stop.wait(0.5)

    def __enter__(self) -> GpuMonitor:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join(timeout=3)

    def as_dict(self) -> dict[str, object]:
        return {
            "baseline_memory_used_mib": self.baseline_mib,
            "peak_memory_used_mib_sampled": self.peak_mib,
            "max_gpu_utilization_percent_sampled": self.max_utilization_percent,
            "sampling_interval_seconds": 0.5,
            "monitor_error": self.error,
        }


class WorkerClient:
    def __init__(self, model: str, *, tokenizer_only: bool = False):
        self.model = model
        self.process: subprocess.Popen[str] | None = None
        spec = MODEL_SPECS[model]
        python = Path(spec.get("python", sys.executable))
        if not python.is_file():
            raise FileNotFoundError(f"Runtime Python executable missing: {python}")
        command = [str(python), "-u", "-m", "evaluation.benchmark.worker", model]
        if tokenizer_only:
            command.append("--tokenizer-only")
        environment = {
            **os.environ,
            "HF_HOME": str(HF_HOME),
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "PYTHONPATH": os.pathsep.join(
                filter(None, [str(PROJECT_ROOT), os.environ.get("PYTHONPATH", "")])
            ),
        }
        self.process = subprocess.Popen(
            command,
            cwd=PROJECT_ROOT,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        try:
            handshake = self._readline(timeout=1800)
        except Exception:
            self.close()
            raise
        if not handshake.get("ready"):
            self.close()
            raise RuntimeError(f"{model} worker failed to initialize: {handshake}")
        self.metadata = handshake["metadata"]

    def _readline(self, timeout: float = 300) -> dict[str, Any]:
        if self.process is None or self.process.stdout is None:
            raise RuntimeError(f"{self.model} worker is not running")
        ready, _, _ = select.select([self.process.stdout], [], [], timeout)
        if not ready:
            raise TimeoutError(f"{self.model} worker response timed out")
        line = self.process.stdout.readline()
        if not line:
            return_code = self.process.poll()
            raise RuntimeError(
                f"{self.model} worker exited without a response (exit={return_code})"
            )
        return parse_worker_response(line, self.model)

    def request(self, operation: str, **payload: object) -> dict[str, Any]:
        if self.process is None or self.process.stdin is None:
            raise RuntimeError(f"{self.model} worker is not running")
        request = json.dumps(
            {"operation": operation, **payload},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        self.process.stdin.write(request + "\n")
        self.process.stdin.flush()
        return self._readline()

    def close(self) -> None:
        process, self.process = self.process, None
        if process is None:
            return
        if process.stdin:
            process.stdin.close()
        if process.poll() is None:
            try:
                process.wait(timeout=120)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)
        if process.stdout:
            process.stdout.close()

    def __enter__(self) -> WorkerClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _decode_vectors(response: dict[str, Any], expected_count: int, dimensions: int) -> list[array.array]:
    shape = response.get("shape")
    if shape != [expected_count, dimensions]:
        raise RuntimeError(
            f"Embedding shape {shape} does not match {(expected_count, dimensions)}"
        )
    raw = array.array("f")
    import base64

    raw.frombytes(base64.b64decode(response["vectors_f32_base64"], validate=True))
    if len(raw) != expected_count * dimensions:
        raise RuntimeError("Embedding response has an invalid float count")
    if sys.byteorder != "little":
        raw.byteswap()
    view = memoryview(raw)
    return [view[i * dimensions : (i + 1) * dimensions] for i in range(expected_count)]


def _start_harrier_server() -> tuple[subprocess.Popen[bytes], tempfile.TemporaryFile[bytes]]:
    spec = MODEL_SPECS["harrier"]
    server = Path(spec["server"])
    model_path = Path(spec["model"])
    if not server.is_file():
        raise FileNotFoundError(f"Harrier llama-server missing: {server}")
    if not model_path.is_file():
        raise FileNotFoundError(f"Harrier GGUF missing: {model_path}")
    log = tempfile.TemporaryFile(mode="w+b")
    process = subprocess.Popen(
        [
            str(server),
            "--model",
            str(model_path),
            "--embedding",
            "--pooling",
            "last",
            "--n-gpu-layers",
            "99",
            "--host",
            "127.0.0.1",
            "--port",
            "8080",
        ],
        env=harrier_environment(),
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    deadline = time.monotonic() + 1800
    while time.monotonic() < deadline:
        if process.poll() is not None:
            log.seek(max(0, log.tell() - 8000))
            detail = log.read().decode("utf-8", errors="replace")
            log.close()
            raise RuntimeError(
                f"Harrier server exited with {process.returncode}:\n{detail}"
            )
        try:
            with urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=2):
                return process, log
        except (urllib.error.URLError, TimeoutError):
            time.sleep(2)
    process.terminate()
    process.wait(timeout=30)
    log.seek(max(0, log.tell() - 8000))
    detail = log.read().decode("utf-8", errors="replace")
    log.close()
    raise TimeoutError(f"Harrier server did not become ready:\n{detail}")


def _stop_harrier_server(
    server: tuple[subprocess.Popen[bytes], tempfile.TemporaryFile[bytes]] | None,
) -> None:
    if server is None:
        return
    process, log = server
    if process.poll() is None:
        process.send_signal(signal.SIGTERM)
        try:
            process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=15)
    log.close()


def _ensure_chunks(data: dict[str, Any]) -> list[dict[str, object]]:
    articles = [
        {"article_id": article_id, "text": article["text"]}
        for article_id, article in sorted(data["articles"].items())
    ]
    with WorkerClient("nomic", tokenizer_only=True) as worker:
        return worker.request("chunk", articles=articles)["chunks"]


def _embed(
    worker: WorkerClient,
    model: str,
    role: str,
    texts: list[str],
    batch_size: int,
    input_ids: list[str] | None = None,
) -> tuple[list[array.array], float, list[dict[str, int | str]]]:
    dimensions = int(MODEL_SPECS[model]["dimensions"])
    vectors: list[array.array] = []
    token_counts: list[dict[str, int | str]] = []
    started = time.perf_counter()
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        response = worker.request("embed", role=role, texts=batch)
        vectors.extend(_decode_vectors(response, len(batch), dimensions))
        counts = response.get("input_token_counts")
        if not isinstance(counts, list) or len(counts) != len(batch):
            raise RuntimeError(f"{model} returned incomplete input token counts")
        token_counts.extend(
            {
                "id": input_ids[start + index] if input_ids else str(start + index),
                "tokens": int(count),
            }
            for index, count in enumerate(counts)
        )
    return vectors, time.perf_counter() - started, token_counts


def _run_model(
    model: str,
    data: dict[str, Any],
    chunks: list[dict[str, object]],
) -> dict[str, Any]:
    spec = MODEL_SPECS[model]
    harrier_server = None
    monitor = GpuMonitor()
    model_started = time.perf_counter()
    server_load_seconds = 0.0
    token_counts: dict[str, list[dict[str, int | str]]] = {}
    with monitor:
        try:
            if model == "harrier":
                server_started = time.perf_counter()
                harrier_server = _start_harrier_server()
                server_load_seconds = time.perf_counter() - server_started
            load_started = time.perf_counter()
            with WorkerClient(model) as worker:
                load_seconds = time.perf_counter() - load_started
                if model == "nomic" and not chunks:
                    chunk_articles = [
                        {"article_id": article_id, "text": article["text"]}
                        for article_id, article in sorted(data["articles"].items())
                    ]
                    chunks = worker.request("chunk", articles=chunk_articles)["chunks"]
                chunk_texts = [str(chunk["text"]) for chunk in chunks]
                chunk_ids = [str(chunk["chunk_id"]) for chunk in chunks]
                chunk_vectors, indexing_seconds, document_token_counts = _embed(
                    worker,
                    model,
                    "document",
                    chunk_texts,
                    int(spec["batch_size"]),
                    chunk_ids,
                )
                token_counts["document"] = document_token_counts
                query_vectors: dict[str, memoryview] = {}
                query_latencies: dict[str, float] = {}
                for query in data["queries"]:
                    vectors, latency, query_token_counts = _embed(
                        worker,
                        model,
                        "query",
                        [query["text"]],
                        int(spec["batch_size"]),
                    )
                    query_vectors[query["query_id"]] = vectors[0]
                    query_latencies[query["query_id"]] = latency
                    token_counts.setdefault("query", []).extend(
                        {
                            "id": query["query_id"],
                            "tokens": int(item["tokens"]),
                        }
                        for item in query_token_counts
                    )
                worker_metadata = worker.metadata
        finally:
            _stop_harrier_server(harrier_server)

    query_scores: dict[str, dict[str, float]] = {}
    similarity_ranked: dict[str, list[dict[str, object]]] = {}
    for query in data["queries"]:
        scores = score_articles(
            query_vectors[query["query_id"]],
            chunks,
            chunk_vectors,
        )
        similarity_ranked[query["query_id"]] = scores
        query_scores[query["query_id"]] = {
            str(item["article_id"]): float(item["score"]) for item in scores
        }

    calibration_query_ids = {
        query_id
        for query_id, partition in data["query_partitions"].items()
        if partition == "calibration"
    }
    threshold = calibrate_threshold(
        query_scores,
        data["judgments"],
        calibration_query_ids,
    )
    candidates_before: dict[str, list[dict[str, object]]] = {}
    final_rankings: dict[str, list[dict[str, object]]] = {}
    query_quality: dict[str, dict[str, object]] = {}
    for query in data["queries"]:
        query_id = query["query_id"]
        candidates = filter_candidates(
            similarity_ranked[query_id], float(threshold["threshold"])
        )
        candidates_before[query_id] = candidates
        final = rank_candidates(candidates, data["articles"])
        final_rankings[query_id] = final
        query_quality[query_id] = query_quality_metrics(
            query_id,
            [str(item["article_id"]) for item in final],
            [str(item["article_id"]) for item in candidates],
            data["judgments"],
            data["articles"],
            data["eligible_article_ids"],
        )

    metrics = _ranking_phase_metrics(
        similarity_ranked,
        candidates_before,
        final_rankings,
        data["judgments"],
        len(data["articles"]),
        data["query_partitions"],
    )

    return {
        "status": "complete",
        "model": model,
        "model_revision": spec["revision"],
        "metadata": worker_metadata,
        "configuration": {
            "precision": worker_metadata.get("precision", spec["precision"]),
            "dimensions": spec["dimensions"],
            "shared_chunk_tokenizer": "Nomic Embed v2 tokenizer",
            "shared_chunk_token_budget": COMMON_CHUNK_TOKENS,
            "chunk_prefix_counted": "search_document: ",
            "chunk_aggregation": "maximum cosine score across article chunks",
            "batch_size": spec["batch_size"],
        },
        "timings": {
            "server_load_seconds": server_load_seconds,
            "model_load_seconds": load_seconds,
            "indexing_seconds": indexing_seconds,
            "query_latency_seconds": query_latencies,
            "total_model_seconds": time.perf_counter() - model_started,
        },
        "token_counts": token_counts,
        "resources": monitor.as_dict(),
        "calibration": threshold,
        "metrics": metrics,
        "queries": {
            query["query_id"]: {
                "text": query["text"],
                "partition": data["query_partitions"][query["query_id"]],
                "similarity_ranked_all": _ranked_article_details(
                    similarity_ranked[query["query_id"]], data["articles"]
                ),
                "retrieved_before_reranking": _ranked_article_details(
                    candidates_before[query["query_id"]], data["articles"]
                ),
                "ranked_after_reranking": _ranked_article_details(
                    final_rankings[query["query_id"]], data["articles"]
                ),
                "quality": query_quality[query["query_id"]],
            }
            for query in data["queries"]
        },
    }


def _markdown_report(run: dict[str, Any]) -> str:
    query_coverage = run["query_coverage"]
    judgment_matrix = run["judgment_matrix"]
    matrix_provenance = judgment_matrix["provenance"]
    lines = [
        "# Informe del benchmark de embeddings",
        "",
        f"- Ejecución: `{run['run_id']}`",
        f"- Instantánea: `{run['snapshot_id']}`",
        f"- Comparación completa: **{'sí' if run['comparison_complete'] else 'no'}**",
        "- Candidatos de embeddings completos: "
        f"**{'sí' if run['embedding_comparison_complete'] else 'no'}**",
        f"- Estado: `{run['status']}`",
        f"- Artículos: {run['article_count']}; consultas: {run['query_count']}",
        "- Consultas y acontecimientos: "
        f"{query_coverage['calibration_query_count']} / "
        f"{query_coverage['calibration_event_count']} en calibración; "
        f"{query_coverage['evaluation_query_count']} / "
        f"{query_coverage['evaluation_event_count']} en evaluación.",
        "- Matriz AI-only: "
        f"`{judgment_matrix['status']}`; "
        f"{judgment_matrix['reviewed_pair_count']}/"
        f"{judgment_matrix['pair_count']} parejas revisadas "
        f"({judgment_matrix['coverage']:.1%}).",
        "- Juez: "
        f"{matrix_provenance['model_version']}; instrucción "
        f"`{matrix_provenance['prompt_version']}` "
        f"(SHA-256 `{matrix_provenance['prompt_sha256']}`).",
        "",
        "Los juicios `ai_reviewed` son resultados de revisión automática, no gold humano. "
        "Las métricas comparativas usan solo consultas de `evaluation`; `calibration` "
        "se reserva para ajustar el umbral. Se separan por estado de revisión y las "
        "parejas `unreviewed` no se interpretan como negativas.",
        "",
        "## Procedencia de revisión",
        "",
    ]
    provenance_summary = run["review_provenance"]
    for status in ("human_reviewed", "ai_reviewed", "unreviewed"):
        counts = provenance_summary["counts_by_review_status"][status]
        lines.append(
            f"- `{status}`: {counts['judgment_count']} juicios; "
            f"{counts['with_provenance']} con procedencia registrada y "
            f"{counts['without_provenance']} sin ella."
        )
    if provenance_summary["ai_review_runs"]:
        lines.extend(["", "Revisiones automáticas registradas:"])
        for review in provenance_summary["ai_review_runs"]:
            lines.append(
                f"- {review['assistant']}; modelo {review['model_version']}; "
                f"instrucción `{review['prompt_version']}` "
                f"(SHA-256 `{review['prompt_sha256']}`); instantánea "
                f"`{review['snapshot_id']}`; {review['judgment_count']} juicios."
            )
    lines.extend(
        [
            "",
            "La falta de procedencia por juicio humano refleja los metadatos disponibles "
            "en el conjunto; no se atribuye una procedencia que no esté registrada.",
            "",
            "## Modelos",
            "",
            "| Modelo | Estado | Revisión | Runtime / precisión | Carga (s) | Indexación (s) | Consulta media (s) | VRAM pico (MiB) | Umbral |",
            "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for model in MODEL_ORDER:
        result = run["models"].get(model)
        if result is None:
            lines.append(f"| {model} | no ejecutado | — | — | — |")
        elif result["status"] != "complete":
            detail = str(result.get("error", "fallo")).replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {model} | fallido: {detail} | — | — | — | — | — | — | — |")
        else:
            timings = result["timings"]
            threshold = result["calibration"]["threshold"]
            query_latencies = list(timings["query_latency_seconds"].values())
            average_query_latency = (
                sum(query_latencies) / len(query_latencies) if query_latencies else 0.0
            )
            revision = result["model_revision"]
            runtime = result["metadata"].get("runtime", "no registrado")
            precision = result["configuration"]["precision"]
            peak_memory = result["resources"]["peak_memory_used_mib_sampled"]
            lines.append(
                f"| {model} | completo | `{revision[:12]}` | {runtime} / {precision} | "
                f"{timings['server_load_seconds'] + timings['model_load_seconds']:.2f} | "
                f"{timings['indexing_seconds']:.2f} | {average_query_latency:.4f} | "
                f"{peak_memory if peak_memory is not None else 'n/d'} | {threshold:.6f} |"
            )
    lines.extend(["", "## Métricas", ""])
    for model, result in run["models"].items():
        if result["status"] != "complete":
            continue
        lines.extend([f"### {model}", ""])
        for phase, label in (
            ("similarity_ranked_all", "Similitud sin aplicar umbral"),
            ("before_reranking", "Candidatos admitidos antes de reordenar"),
            ("after_reranking", "Después de reordenar"),
        ):
            lines.append(f"**{label}** (`{phase}`)")
            lines.append("")
            lines.append("| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |")
            lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
            groups = result["metrics"][phase]
            for status in ("human_reviewed", "ai_reviewed", "unreviewed"):
                group = groups[status]
                values = group["macro_metrics_over_queries_with_relevant_judgments"]
                def fmt(value: object) -> str:
                    return "n/d" if value is None else f"{float(value):.4f}"
                lines.append(
                    f"| {status} | {group['coverage']:.3f} | "
                    f"{group['queries_with_relevant_judgments']} | "
                    f"{fmt(values['recall_at_5'])} | {fmt(values['recall_at_10'])} | "
                    f"{fmt(values['mrr'])} | {fmt(values['ndcg_at_10'])} |"
                )
            lines.append("")
        lines.extend(["#### Resultados por consulta", ""])
        for query_id, query_result in result["queries"].items():
            quality = query_result["quality"]
            lines.append(
                f"- `{query_id}` ({query_result['partition']}): "
                f"{query_result['text']} "
                f"{quality['retrieved_candidate_count']} candidatos; "
                f"abstención={quality['abstained']}; "
                f"sin respuesta según revisión automática="
                f"{quality['ai_reviewed_no_answer']}."
            )
            for item in query_result["ranked_after_reranking"][:5]:
                editorial_date = item["editorial_date"]
                normalized_date = (
                    editorial_date.get("normalized")
                    if isinstance(editorial_date, dict)
                    else None
                )
                source_paths = ", ".join(item["source_paths"])
                lines.append(
                    f"  - #{item['rank']} `{item['article_id']}` "
                    f"({normalized_date or 'fecha desconocida'}; "
                    f"{source_paths}); coseno={item['score']:.6f}."
                )
            if query_result["partition"] == "calibration":
                lines.append(
                    "  - Métricas comparativas excluidas: esta consulta pertenece "
                    "a calibración del umbral."
                )
                continue
            for status in ("human_reviewed", "ai_reviewed", "unreviewed"):
                status_metrics = result["metrics"]["after_reranking"][status][
                    "per_query"
                ][query_id]
                quality_status = quality["by_review_status"][status]
                lines.append(
                    f"  - {status}: {status_metrics['judged_pair_count']} parejas; "
                    f"{status_metrics['relevant_count']} relevantes; "
                    f"Recall@5={fmt(status_metrics['metrics']['recall_at_5']) if status_metrics['metrics'] else 'n/d'}; "
                    f"RR={fmt(status_metrics['metrics']['mrr']) if status_metrics['metrics'] else 'n/d'}; "
                    f"artículo más reciente recuperado="
                    f"{quality_status['latest_relevant_recovered_before_ranking']}."
                )
        lines.append("")
        lines.append(
            "Las listas completas con puntuaciones y los detalles de cobertura "
            "se conservan en `run.json`."
        )
        lines.append("")
    lines.extend(
        [
            "## Limitaciones",
            "",
            "- El conjunto es pequeño y combina juicios humanos con revisión automática; no se deben mezclar como una única referencia gold.",
            "- La calibración optimiza F1 micro sobre los pares revisados de acontecimientos de calibración; su tamaño limita la generalización.",
            "- La diversidad lexical es un proxy textual, no una evaluación de enfoques editoriales.",
            "- La memoria GPU es un máximo muestreado cada 0,5 segundos; no equivale a una medida de pico exacta.",
            "- Los vectores se agregan por artículo mediante el máximo coseno de sus fragmentos.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_benchmark(
    *,
    models: list[str],
    output_dir: Path,
    smoke: bool = False,
    started_at: datetime | None = None,
) -> dict[str, Any]:
    if len(set(models)) != len(models):
        raise ValueError("Each model may be run only once per benchmark")
    unknown_models = sorted(set(models) - set(MODEL_SPECS))
    if unknown_models:
        raise ValueError(f"Unknown embedding models: {unknown_models}")
    run_started_at = started_at or datetime.now(timezone.utc)
    data = load_benchmark_data()
    if smoke:
        data = calibration_smoke_data(data)
    chunks: list[dict[str, object]] | None = None
    results: dict[str, Any] = {}
    if any(model != "nomic" for model in models):
        try:
            chunks = _ensure_chunks(data)
        except Exception as error:
            for model in models:
                results[model] = {
                    "status": "failed",
                    "model": model,
                    "error": f"Shared chunk preparation failed: {type(error).__name__}: {error}",
                    "traceback": traceback.format_exc(),
                }
    for model in models:
        if model in results:
            continue
        try:
            results[model] = _run_model(model, data, chunks or [])
        except Exception as error:
            results[model] = {
                "status": "failed",
                "model": model,
                "error": f"{type(error).__name__}: {error}",
                "traceback": traceback.format_exc(),
            }

    expected_complete = set(models) == set(MODEL_ORDER)
    completed = all(
        results.get(model, {}).get("status") == "complete"
        for model in MODEL_ORDER
    )
    embedding_comparison_complete = completed and expected_complete
    comparison_complete = (
        embedding_comparison_complete
        and data["judgment_matrix"]["status"] == "complete"
    )
    run = {
        "schema_version": 1,
        "run_id": run_started_at.strftime("%Y%m%dT%H%M%SZ"),
        "created_at": run_started_at.isoformat(),
        "status": "complete" if comparison_complete else "partial",
        "comparison_complete": comparison_complete,
        "embedding_comparison_complete": embedding_comparison_complete,
        "snapshot_id": data["snapshot_id"],
        "article_count": len(data["articles"]),
        "query_count": len(data["queries"]),
        "query_coverage": data["query_coverage"],
        "judgment_matrix": data["judgment_matrix"],
        "query_partitions": data["query_partitions"],
        "review_status_counts": {
            status: sum(row.get("review_status") == status for row in data["judgments"])
            for status in ("human_reviewed", "ai_reviewed", "unreviewed")
        },
        "review_provenance": _review_provenance_summary(data["judgments"]),
        "judgment_matrix": data["judgment_matrix"],
        "date_coverage": date_coverage(data["articles"]),
        "sample": data.get("sample"),
        "method": {
            "inference_order": models,
            "shared_chunk_tokenizer": "Nomic Embed v2 tokenizer",
            "shared_chunk_token_budget": COMMON_CHUNK_TOKENS,
            "document_chunk_prefix": "search_document: ",
            "chunk_aggregation": "maximum cosine score per article",
            "calibration_partition_only": True,
            "threshold_objective": "micro-F1 on reviewed calibration pairs",
            "candidate_threshold_inclusive": True,
            "reranking": "newest known editorial day first, then greedy lexical diversity; undated last",
            "review_metrics_separated": True,
            "ranking_metrics_partition": "evaluation only; calibration excluded",
        },
        "models": results,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "run.json").write_text(
        json.dumps(run, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    (output_dir / "report.md").write_text(_markdown_report(run), encoding="utf-8")
    for model, result in results.items():
        (output_dir / f"{model}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    return run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--models",
        nargs="+",
        choices=sorted(MODEL_SPECS),
        default=list(MODEL_ORDER),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Directory for this run (defaults to evaluation/results/<run-id>)",
    )
    parser.add_argument(
        "--calibration-smoke",
        action="store_true",
        help="Run a small calibration-only sample; not a comparable benchmark",
    )
    args = parser.parse_args()
    started_at = datetime.now(timezone.utc)
    output_dir = args.output_dir or (
        PROJECT_ROOT
        / "evaluation/results"
        / started_at.strftime("%Y%m%dT%H%M%SZ")
    )
    run = run_benchmark(
        models=args.models,
        output_dir=output_dir,
        smoke=args.calibration_smoke,
        started_at=started_at,
    )
    print(
        f"Benchmark {run['status']}: {output_dir}; "
        f"complete comparison={run['comparison_complete']}"
    )


if __name__ == "__main__":
    main()
