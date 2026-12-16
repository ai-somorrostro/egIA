"""Reproducible PostgreSQL write, index-impact, and storage benchmark for egIA.

Measures row-by-row ``INSERT``, ``executemany``, multi-row ``INSERT ... VALUES``,
idempotent ``INSERT ... ON CONFLICT DO UPDATE``, ``COPY FROM STDIN``, and the
impact of maintaining B-tree + GIN indexes during load vs. building them afterwards.

Uses an isolated temporary/benchmark schema (``bench_egia_write`` by default) so
production tables are never modified.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from storage.postgres.db import PostgresConfig, get_connection

DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "results"
DEFAULT_SCHEMA = "bench_egia_write"

_MEDIA_CHOICES = ("elpais", "elmundo", "rtve", "eldiario", "20minutos", "antena3")
_TOPIC_CHOICES = ("politica_nacional", "economia", "sociedad", "internacional", "ciencia_tecnologia")


def generate_synthetic_articles(count: int, *, seed_offset: int = 0) -> list[dict[str, Any]]:
    """Generate ``count`` realistic synthetic article rows matching ``articles`` schema."""
    base_dt = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
    rows: list[dict[str, Any]] = []
    for i in range(count):
        idx = i + seed_offset
        media = _MEDIA_CHOICES[idx % len(_MEDIA_CHOICES)]
        topic = _TOPIC_CHOICES[idx % len(_TOPIC_CHOICES)]
        pub_dt = base_dt - timedelta(minutes=idx % 10000)
        url = f"https://www.{media}.es/{topic}/2026-12-16/articulo-{idx}.html"
        article_id = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        title = f"Titular de prueba {idx} sobre {topic.replace('_', ' ')} en {media}"
        title_norm = title.lower()
        body = (
            f"Cuerpo sintético del artículo {idx} publicado por {media} sobre {topic}. "
            "Incluye cifras económicas, declaraciones institucionales y contexto verificable "
            "para evaluar el rendimiento de escritura e indexación en PostgreSQL."
        )
        rows.append(
            {
                "article_id": article_id,
                "media_slug": media,
                "topic_slug": topic,
                "title": title,
                "title_norm": title_norm,
                "description": f"Entradilla de resumen para el artículo {idx}.",
                "url": url,
                "body": body,
                "published_at_utc": pub_dt,
                "published_date": pub_dt.date(),
                "word_count": len(body.split()),
                "char_count": len(body),
            }
        )
    return rows


def estimate_payload_bytes(rows: Sequence[dict[str, Any]]) -> int:
    """Estimate UTF-8 payload size in bytes for a batch of generated article dicts."""
    total = 0
    for row in rows:
        total += (
            len(row["article_id"])
            + len(row["media_slug"])
            + len(row["topic_slug"])
            + len(row["title"])
            + len(row["title_norm"])
            + len(row["description"] or "")
            + len(row["url"])
            + len(row["body"])
        )
    return total


def _create_bench_table(cur: Any, schema: str, table: str, *, with_indexes: bool) -> None:
    cur.execute(f"CREATE SCHEMA IF NOT EXISTS {schema};")
    cur.execute(f"DROP TABLE IF EXISTS {schema}.{table} CASCADE;")
    cur.execute(
        f"""
        CREATE TABLE {schema}.{table} (
            article_id       VARCHAR(64) PRIMARY KEY,
            media_slug       VARCHAR(64) NOT NULL,
            topic_slug       VARCHAR(64) NOT NULL,
            title            TEXT NOT NULL,
            title_norm       TEXT NOT NULL,
            description      TEXT,
            url              TEXT NOT NULL UNIQUE,
            body             TEXT NOT NULL,
            published_at_utc TIMESTAMPTZ,
            published_date   DATE,
            word_count       INTEGER NOT NULL,
            char_count       INTEGER NOT NULL
        );
        """
    )
    if with_indexes:
        _create_bench_indexes(cur, schema, table)


def _create_bench_indexes(cur: Any, schema: str, table: str) -> None:
    cur.execute(
        f"CREATE INDEX IF NOT EXISTS idx_{table}_media_pub ON {schema}.{table} (media_slug, published_at_utc DESC);"
    )
    cur.execute(
        f"CREATE INDEX IF NOT EXISTS idx_{table}_pub_date ON {schema}.{table} (published_date DESC);"
    )
    cur.execute(
        f"CREATE INDEX IF NOT EXISTS idx_{table}_fts ON {schema}.{table} "
        "USING GIN (to_tsvector('spanish', COALESCE(title, '') || ' ' || COALESCE(body, '')));"
    )


def _measure_relation_sizes(cur: Any, schema: str, table: str) -> dict[str, int]:
    cur.execute(
        """
        SELECT
            pg_table_size(%s) AS table_bytes,
            pg_indexes_size(%s) AS indexes_bytes,
            pg_total_relation_size(%s) AS total_bytes;
        """,
        (f"{schema}.{table}", f"{schema}.{table}", f"{schema}.{table}"),
    )
    row = cur.fetchone()
    if not row:
        return {"table_bytes": 0, "indexes_bytes": 0, "total_bytes": 0}
    return {
        "table_bytes": int(row[0] or 0),
        "indexes_bytes": int(row[1] or 0),
        "total_bytes": int(row[2] or 0),
    }


_ROW_COLUMNS = (
    "article_id",
    "media_slug",
    "topic_slug",
    "title",
    "title_norm",
    "description",
    "url",
    "body",
    "published_at_utc",
    "published_date",
    "word_count",
    "char_count",
)


def _row_tuple(row: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(row[col] for col in _ROW_COLUMNS)


def _run_row_by_row(cur: Any, schema: str, table: str, rows: Sequence[dict[str, Any]]) -> None:
    sql = (
        f"INSERT INTO {schema}.{table} ({', '.join(_ROW_COLUMNS)}) "
        f"VALUES ({', '.join(['%s'] * len(_ROW_COLUMNS))});"
    )
    for row in rows:
        cur.execute(sql, _row_tuple(row))


def _run_executemany(cur: Any, schema: str, table: str, rows: Sequence[dict[str, Any]]) -> None:
    sql = (
        f"INSERT INTO {schema}.{table} ({', '.join(_ROW_COLUMNS)}) "
        f"VALUES ({', '.join(['%s'] * len(_ROW_COLUMNS))});"
    )
    cur.executemany(sql, [_row_tuple(r) for r in rows])


def _run_batch_values(
    cur: Any,
    schema: str,
    table: str,
    rows: Sequence[dict[str, Any]],
    *,
    batch_size: int = 500,
    on_conflict: bool = False,
) -> None:
    placeholder = "(" + ", ".join(["%s"] * len(_ROW_COLUMNS)) + ")"
    conflict_clause = (
        " ON CONFLICT (article_id) DO UPDATE SET "
        "title = EXCLUDED.title, body = EXCLUDED.body, word_count = EXCLUDED.word_count"
        if on_conflict
        else ""
    )
    for start in range(0, len(rows), batch_size):
        chunk = rows[start : start + batch_size]
        values_sql = ", ".join([placeholder] * len(chunk))
        params: list[Any] = []
        for row in chunk:
            params.extend(_row_tuple(row))
        sql = (
            f"INSERT INTO {schema}.{table} ({', '.join(_ROW_COLUMNS)}) "
            f"VALUES {values_sql}{conflict_clause};"
        )
        cur.execute(sql, params)


def _run_copy(cur: Any, schema: str, table: str, rows: Sequence[dict[str, Any]]) -> None:
    sql = f"COPY {schema}.{table} ({', '.join(_ROW_COLUMNS)}) FROM STDIN"
    with cur.copy(sql) as copy:
        for row in rows:
            copy.write_row(_row_tuple(row))


def run_single_benchmark(
    conn: Any,
    *,
    strategy: str,
    rows: Sequence[dict[str, Any]],
    schema: str = DEFAULT_SCHEMA,
    batch_size: int = 500,
) -> dict[str, Any]:
    """Execute one benchmark strategy for ``rows`` and collect timing + storage stats."""
    table = f"articles_{strategy}"
    with_indexes = strategy != "copy_then_indexes"
    payload_bytes = estimate_payload_bytes(rows)

    with conn.transaction():
        with conn.cursor() as cur:
            _create_bench_table(cur, schema, table, with_indexes=with_indexes)

    t0 = time.perf_counter()
    with conn.transaction():
        with conn.cursor() as cur:
            if strategy == "row_by_row":
                _run_row_by_row(cur, schema, table, rows)
            elif strategy == "executemany":
                _run_executemany(cur, schema, table, rows)
            elif strategy == "batch_values":
                _run_batch_values(cur, schema, table, rows, batch_size=batch_size, on_conflict=False)
            elif strategy == "batch_on_conflict":
                _run_batch_values(cur, schema, table, rows, batch_size=batch_size, on_conflict=True)
            elif strategy == "copy":
                _run_copy(cur, schema, table, rows)
            elif strategy == "copy_then_indexes":
                _run_copy(cur, schema, table, rows)
                _create_bench_indexes(cur, schema, table)
            else:
                raise ValueError(f"Unknown benchmark strategy: {strategy!r}")
    duration_s = max(1e-6, time.perf_counter() - t0)

    with conn.cursor() as cur:
        sizes = _measure_relation_sizes(cur, schema, table)
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS {schema}.{table} CASCADE;")

    count = len(rows)
    mb_total = payload_bytes / (1024 * 1024)
    return {
        "strategy": strategy,
        "rows": count,
        "with_indexes_during_load": with_indexes,
        "payload_bytes": payload_bytes,
        "duration_s": round(duration_s, 4),
        "rows_per_s": round(count / duration_s, 1),
        "mb_per_s": round(mb_total / duration_s, 3),
        **sizes,
    }


def aggregate_benchmark_runs(raw_runs: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate repeated benchmark runs by ``(strategy, rows)`` computing median and stdev."""
    grouped: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for run in raw_runs:
        grouped.setdefault((str(run["strategy"]), int(run["rows"])), []).append(run)

    aggregated: list[dict[str, Any]] = []
    for (strategy, count), items in grouped.items():
        durations = [float(i["duration_s"]) for i in items]
        throughputs = [float(i["rows_per_s"]) for i in items]
        mb_rates = [float(i["mb_per_s"]) for i in items]
        aggregated.append(
            {
                "strategy": strategy,
                "rows": count,
                "repeats": len(items),
                "with_indexes_during_load": bool(items[0]["with_indexes_during_load"]),
                "median_duration_s": round(statistics.median(durations), 4),
                "stdev_duration_s": round(statistics.stdev(durations), 4) if len(durations) > 1 else 0.0,
                "median_rows_per_s": round(statistics.median(throughputs), 1),
                "median_mb_per_s": round(statistics.median(mb_rates), 3),
                "table_bytes": int(items[-1]["table_bytes"]),
                "indexes_bytes": int(items[-1]["indexes_bytes"]),
                "total_bytes": int(items[-1]["total_bytes"]),
            }
        )
    aggregated.sort(key=lambda item: (item["rows"], -item["median_rows_per_s"]))
    return aggregated


def run_read_explain_suite(conn: Any) -> list[dict[str, Any]]:
    """Run ``EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`` over core read queries on ``articles``."""
    queries = [
        (
            "recent_by_media",
            "SELECT article_id, title, published_at_utc FROM articles a "
            "JOIN media_sources m ON m.media_id = a.media_id "
            "WHERE m.slug = 'elpais' ORDER BY a.published_at_utc DESC NULLS LAST LIMIT 20;",
        ),
        (
            "daily_report_by_date",
            "SELECT article_id, title, word_count FROM articles "
            "WHERE published_date = CURRENT_DATE ORDER BY published_at_utc DESC LIMIT 30;",
        ),
        (
            "spanish_full_text_search",
            "SELECT article_id, title FROM articles "
            "WHERE search_vector @@ websearch_to_tsquery('spanish', 'economia inflacion') LIMIT 15;",
        ),
    ]
    results: list[dict[str, Any]] = []
    with conn.cursor() as cur:
        for name, sql in queries:
            cur.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}")
            row = cur.fetchone()
            plan_json = row[0][0] if row and row[0] else {}
            plan_node = plan_json.get("Plan", {})
            results.append(
                {
                    "query": name,
                    "node_type": plan_node.get("Node Type", "unknown"),
                    "index_name": plan_node.get("Index Name"),
                    "execution_time_ms": plan_json.get("Execution Time"),
                    "planning_time_ms": plan_json.get("Planning Time"),
                }
            )
    return results


def build_recommendation(aggregated: Sequence[dict[str, Any]]) -> str:
    """Produce a concise data-driven PostgreSQL ingestion recommendation."""
    if not aggregated:
        return "No benchmark measurements available."
    max_rows = max(item["rows"] for item in aggregated)
    top_tier = [item for item in aggregated if item["rows"] == max_rows]
    fastest = max(top_tier, key=lambda item: item["median_rows_per_s"])
    idempotent = next((item for item in top_tier if item["strategy"] == "batch_on_conflict"), None)
    parts = [
        f"Para carga masiva de {max_rows} filas, la estrategia más rápida fue "
        f"'{fastest['strategy']}' ({fastest['median_rows_per_s']} filas/s, "
        f"{fastest['median_mb_per_s']} MB/s, mediana {fastest['median_duration_s']}s)."
    ]
    if idempotent:
        parts.append(
            f"Para el flujo continuo idempotente, 'batch_on_conflict' alcanzó "
            f"{idempotent['median_rows_per_s']} filas/s ({idempotent['median_duration_s']}s), "
            "combinable con tabla temporal + COPY como implementa storage/postgres/db.py."
        )
    return " ".join(parts)


def run_benchmark_suite(
    *,
    sizes: Sequence[int] = (1000, 10000, 100000),
    repeats: int = 3,
    strategies: Sequence[str] = (
        "row_by_row",
        "executemany",
        "batch_values",
        "batch_on_conflict",
        "copy",
        "copy_then_indexes",
    ),
    max_row_by_row: int = 5000,
    batch_size: int = 500,
    schema: str = DEFAULT_SCHEMA,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    include_read_explain: bool = False,
    connection_factory: Callable[[PostgresConfig], Any] = get_connection,
    pg_config: PostgresConfig | None = None,
) -> dict[str, Any]:
    """Execute the full PostgreSQL write benchmark suite and save CSV + JSON artifacts."""
    cfg = pg_config or PostgresConfig.from_env()
    raw_runs: list[dict[str, Any]] = []
    explain_results: list[dict[str, Any]] = []

    with connection_factory(cfg) as conn:
        for size in sizes:
            rows = generate_synthetic_articles(size)
            for strategy in strategies:
                if strategy == "row_by_row" and size > max_row_by_row:
                    continue
                for _repeat in range(repeats):
                    raw_runs.append(
                        run_single_benchmark(
                            conn,
                            strategy=strategy,
                            rows=rows,
                            schema=schema,
                            batch_size=batch_size,
                        )
                    )
        if include_read_explain:
            explain_results = run_read_explain_suite(conn)
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE;")

    aggregated = aggregate_benchmark_runs(raw_runs)
    recommendation = build_recommendation(aggregated)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = output_dir / stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    csv_path = run_dir / "bench_postgres_write.csv"
    json_path = run_dir / "bench_postgres_write.json"

    if aggregated:
        fieldnames = list(aggregated[0].keys())
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(aggregated)

    payload = {
        "ran_at_utc": datetime.now(timezone.utc).isoformat(),
        "sizes": list(sizes),
        "repeats": repeats,
        "strategies": list(strategies),
        "aggregated": aggregated,
        "raw_runs": raw_runs,
        "read_explain": explain_results,
        "recommendation": recommendation,
        "csv_path": str(csv_path),
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    payload["json_path"] = str(json_path)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="egIA PostgreSQL write & storage benchmark.")
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000, 100000])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--max-row-by-row", type=int, default=5000)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--read-explain", action="store_true")
    args = parser.parse_args(argv)

    summary = run_benchmark_suite(
        sizes=args.sizes,
        repeats=args.repeats,
        batch_size=args.batch_size,
        max_row_by_row=args.max_row_by_row,
        output_dir=args.output_dir,
        include_read_explain=args.read_explain,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
