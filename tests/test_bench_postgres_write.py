"""Unit tests for PostgreSQL write benchmark suite."""

from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from benchmarks.bench_postgres_write import (
    aggregate_benchmark_runs,
    generate_synthetic_articles,
    run_benchmark_suite,
)


class _FakeCopy:
    def __init__(self) -> None:
        self.written: list[tuple[Any, ...]] = []

    def __enter__(self) -> _FakeCopy:
        return self

    def __exit__(self, *_args: Any) -> None:
        return None

    def write_row(self, row: tuple[Any, ...]) -> None:
        self.written.append(row)


class _FakeCursor:
    def __init__(self) -> None:
        self.executed: list[str] = []
        self.copy_count = 0
        self.last_query = ""

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *_args: Any) -> None:
        return None

    def execute(self, sql: str, params: Any = None) -> None:
        self.last_query = sql
        self.executed.append(sql)

    def executemany(self, sql: str, seq: list[tuple[Any, ...]]) -> None:
        self.last_query = sql
        self.executed.append(sql)

    def copy(self, sql: str) -> _FakeCopy:
        self.last_query = sql
        self.copy_count += 1
        return _FakeCopy()

    def fetchone(self) -> tuple[Any, ...]:
        if "EXPLAIN" in self.last_query:
            return ([{"Plan": {"Node Type": "Index Scan", "Index Name": "idx_articles_media_published"}, "Execution Time": 0.42, "Planning Time": 0.11}],)
        return (1048576, 524288, 1572864)


class _FakeTx:
    def __enter__(self) -> _FakeTx:
        return self

    def __exit__(self, *_args: Any) -> None:
        return None


class _FakeConn:
    def __init__(self) -> None:
        self.cur = _FakeCursor()

    def __enter__(self) -> _FakeConn:
        return self

    def __exit__(self, *_args: Any) -> None:
        return None

    def transaction(self) -> _FakeTx:
        return _FakeTx()

    def cursor(self) -> _FakeCursor:
        return self.cur


class PostgresWriteBenchmarkTests(unittest.TestCase):
    def test_synthetic_articles_and_aggregation(self) -> None:
        rows = generate_synthetic_articles(50)
        self.assertEqual(len(rows), 50)
        self.assertEqual(len({r["article_id"] for r in rows}), 50)

        agg = aggregate_benchmark_runs(
            [
                {
                    "strategy": "copy",
                    "rows": 1000,
                    "with_indexes_during_load": True,
                    "duration_s": 0.1,
                    "rows_per_s": 10000.0,
                    "mb_per_s": 5.0,
                    "table_bytes": 1000,
                    "indexes_bytes": 500,
                    "total_bytes": 1500,
                },
                {
                    "strategy": "copy",
                    "rows": 1000,
                    "with_indexes_during_load": True,
                    "duration_s": 0.2,
                    "rows_per_s": 5000.0,
                    "mb_per_s": 2.5,
                    "table_bytes": 1000,
                    "indexes_bytes": 500,
                    "total_bytes": 1500,
                },
            ]
        )
        self.assertEqual(len(agg), 1)
        self.assertEqual(agg[0]["median_duration_s"], 0.15)
        self.assertGreater(agg[0]["stdev_duration_s"], 0.0)

    def test_benchmark_suite_runs_all_strategies_and_exports_csv_json(self) -> None:
        fake_conn = _FakeConn()
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_benchmark_suite(
                sizes=[50, 200],
                repeats=2,
                max_row_by_row=100,
                batch_size=25,
                output_dir=Path(tmp),
                include_read_explain=True,
                connection_factory=lambda _cfg: fake_conn,
            )

            self.assertTrue(Path(summary["csv_path"]).exists())
            self.assertTrue(Path(summary["json_path"]).exists())
            # Size 50 has all 6 strategies; size 200 skips row_by_row (>100) -> 5 strategies = 11 aggregated rows
            self.assertEqual(len(summary["aggregated"]), 11)
            self.assertEqual(len(summary["read_explain"]), 3)
            self.assertIn("batch_on_conflict", summary["recommendation"])

            with Path(summary["csv_path"]).open(encoding="utf-8") as fh:
                csv_rows = list(csv.DictReader(fh))
            self.assertEqual(len(csv_rows), 11)
            parsed = json.loads(Path(summary["json_path"]).read_text(encoding="utf-8"))
            self.assertEqual(len(parsed["raw_runs"]), 22)


if __name__ == "__main__":
    unittest.main()
