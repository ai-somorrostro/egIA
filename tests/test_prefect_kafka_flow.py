"""Unit tests for Prefect-Kafka orchestration, task dependencies, DLQ thresholds, and cleaned.articles consumer."""

from __future__ import annotations

import importlib
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch


def _install_prefect_stubs() -> dict[str, Any]:
    """Provide lightweight Prefect stubs when running outside the pipeline Docker image."""
    recorded: dict[str, Any] = {"artifacts": [], "tasks": [], "flows": []}

    prefect_mod = types.ModuleType("prefect")
    schedules_mod = types.ModuleType("prefect.schedules")
    artifacts_mod = types.ModuleType("prefect.artifacts")

    class _Logger:
        def info(self, *_args: Any, **_kwargs: Any) -> None:
            pass

        def warning(self, *_args: Any, **_kwargs: Any) -> None:
            pass

        def error(self, *_args: Any, **_kwargs: Any) -> None:
            pass

    def get_run_logger() -> _Logger:
        return _Logger()

    def task(**kwargs: Any):
        def decorator(fn):
            recorded["tasks"].append({"name": kwargs.get("name", fn.__name__), "kwargs": kwargs})

            def wrapper(*args: Any, **call_kwargs: Any):
                call_kwargs.pop("wait_for", None)
                return fn(*args, **call_kwargs)

            wrapper.__name__ = fn.__name__
            wrapper.fn = fn
            wrapper.task_config = kwargs
            return wrapper

        return decorator

    def flow(**kwargs: Any):
        def decorator(fn):
            recorded["flows"].append({"name": kwargs.get("name", fn.__name__), "kwargs": kwargs})

            def wrapper(*args: Any, **call_kwargs: Any):
                return fn(*args, **call_kwargs)

            wrapper.__name__ = fn.__name__
            wrapper.fn = fn
            wrapper.flow_config = kwargs
            wrapper.serve = lambda **_kw: None
            return wrapper

        return decorator

    class Cron:
        def __init__(self, expr: str, timezone: str = "UTC") -> None:
            self.expr = expr
            self.timezone = timezone

    def create_markdown_artifact(**kwargs: Any) -> None:
        recorded["artifacts"].append(kwargs)

    prefect_mod.flow = flow
    prefect_mod.task = task
    prefect_mod.get_run_logger = get_run_logger
    schedules_mod.Cron = Cron
    artifacts_mod.create_markdown_artifact = create_markdown_artifact

    sys.modules["prefect"] = prefect_mod
    sys.modules["prefect.schedules"] = schedules_mod
    sys.modules["prefect.artifacts"] = artifacts_mod
    return recorded


def _install_kafka_stubs_if_missing() -> None:
    """Provide minimal confluent_kafka stubs when running outside Docker."""
    if "confluent_kafka" in sys.modules:
        return
    try:
        import confluent_kafka  # noqa: F401
        return
    except ImportError:
        pass

    ck_mod = types.ModuleType("confluent_kafka")
    ck_admin_mod = types.ModuleType("confluent_kafka.admin")

    class _StubClient:
        def __init__(self, *_args: Any, **_kwargs: Any) -> None:
            pass

    ck_mod.Consumer = _StubClient
    ck_mod.Producer = _StubClient
    ck_admin_mod.AdminClient = _StubClient
    ck_admin_mod.NewTopic = _StubClient
    sys.modules["confluent_kafka"] = ck_mod
    sys.modules["confluent_kafka.admin"] = ck_admin_mod


_install_kafka_stubs_if_missing()
_STUB_RECORDED = _install_prefect_stubs()
# Force reload so module binds cleanly to stubs if imported earlier
if "pipeline.flows.ingest_and_clean_flow" in sys.modules:
    importlib.reload(sys.modules["pipeline.flows.ingest_and_clean_flow"])

from pipeline.flows import ingest_and_clean_flow as flow_mod  # noqa: E402
from pipeline.streaming.consumers.cleaned_article_consumer import consume_cleaned_articles  # noqa: E402


class _FakeMsg:
    def __init__(self, value: bytes, offset: int = 0) -> None:
        self._value = value
        self._offset = offset

    def value(self) -> bytes:
        return self._value

    def offset(self) -> int:
        return self._offset

    def error(self) -> None:
        return None


class _FakeConsumer:
    def __init__(self, messages: list[_FakeMsg]) -> None:
        self._messages = list(messages)
        self._idx = 0
        self.committed: list[int] = []
        self.closed = False

    def poll(self, timeout: float = 1.0) -> _FakeMsg | None:
        if self._idx >= len(self._messages):
            return None
        m = self._messages[self._idx]
        self._idx += 1
        return m

    def commit(self, message: _FakeMsg, asynchronous: bool = False) -> None:
        self.committed.append(message.offset())

    def close(self) -> None:
        self.closed = True


class PrefectKafkaFlowTests(unittest.TestCase):
    def test_cleaned_article_consumer_verifies_files_and_commits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cleaned_dir = Path(tmp)
            article_file = cleaned_dir / "elpais" / "2026-12-16" / "a1.md"
            article_file.parent.mkdir(parents=True, exist_ok=True)
            article_file.write_text("---\narticle_id: a1\n---\n\ncuerpo\n", encoding="utf-8")

            msgs = [
                _FakeMsg(
                    json.dumps({"relative_path": "elpais/2026-12-16/a1.md", "cleaned_path": str(article_file)}).encode(),
                    offset=0,
                ),
                _FakeMsg(
                    json.dumps({"relative_path": "elpais/2026-12-16/missing.md", "cleaned_path": "/tmp/missing.md"}).encode(),
                    offset=1,
                ),
            ]
            fake_consumer = _FakeConsumer(msgs)

            with (
                patch("pipeline.streaming.consumers.cleaned_article_consumer.ensure_topics"),
                patch("pipeline.streaming.consumers.cleaned_article_consumer.build_consumer", return_value=fake_consumer),
            ):
                summary = consume_cleaned_articles(
                    cleaned_dir=cleaned_dir,
                    bootstrap_servers="fake:9092",
                    max_messages=2,
                )

            self.assertEqual(summary["consumed"], 2)
            self.assertEqual(summary["valid_articles"], 1)
            self.assertEqual(summary["missing_files"], 1)
            self.assertEqual(summary["errors"], 0)
            self.assertEqual(fake_consumer.committed, [0, 1])
            self.assertEqual(summary["cleaned_paths"], [str(article_file)])

    def test_flow_executes_kafka_stages_in_strict_order_and_publishes_artifact(self) -> None:
        _STUB_RECORDED["artifacts"].clear()
        call_order: list[str] = []

        def fake_scrape(**_kwargs: Any) -> dict[str, Any]:
            call_order.append("scrape")
            return {
                "initial_run": False,
                "today_only": True,
                "saved_ok": 2,
                "discovered_unique": 2,
                "skipped_old_date": 0,
                "skipped_duplicate": 0,
                "scrape_errors_count": 0,
                "written_md_files": [],
            }

        def fake_publish(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
            call_order.append("publish_raw")
            return {"topic": "raw.articles", "queued": 2, "published": 2, "errors_count": 0, "errors": []}

        def fake_consume_clean(**_kwargs: Any) -> dict[str, Any]:
            call_order.append("consume_raw_clean")
            return {"consumed": 2, "cleaned_ok": 2, "skipped": 0, "dlq_sent": 0, "errors": 0}

        def fake_consume_cleaned(**_kwargs: Any) -> dict[str, Any]:
            call_order.append("consume_cleaned")
            return {"consumed": 2, "valid_articles": 2, "missing_files": 0, "errors": 0, "cleaned_paths": []}

        def fake_polars(**_kwargs: Any) -> dict[str, Any]:
            call_order.append("polars")
            return {
                "input_rows": 2,
                "filtered_non_editorial_or_short": 0,
                "deduplicated_rows": 0,
                "output_rows": 2,
                "total_words": 200,
                "avg_word_count": 100.0,
                "output_parquet": "/tmp/articles.parquet",
                "output_summary": "/tmp/polars_summary.json",
            }

        def fake_pg(**_kwargs: Any) -> dict[str, Any]:
            call_order.append("postgres")
            return {"upserted_articles": 2, "authors_linked": 1, "tags_linked": 2, "duration_ms": 12}

        def fake_es(**_kwargs: Any) -> dict[str, Any]:
            call_order.append("elasticsearch")
            return {"new_articles_processed": 2, "skipped_existing": 0, "indexed_chunks": 4, "duration_ms": 25}

        with (
            patch.object(flow_mod, "run_scraper_once", side_effect=fake_scrape),
            patch.object(flow_mod, "discover_markdown_files", return_value=[]),
            patch.object(flow_mod, "publish_raw_articles", side_effect=fake_publish),
            patch.object(flow_mod, "consume_and_clean", side_effect=fake_consume_clean),
            patch.object(flow_mod, "consume_cleaned_articles", side_effect=fake_consume_cleaned),
            patch.object(flow_mod, "run_polars_pipeline", side_effect=fake_polars),
            patch.object(flow_mod, "sync_parquet_to_postgres", side_effect=fake_pg),
            patch.object(flow_mod, "sync_parquet_to_elasticsearch", side_effect=fake_es),
        ):
            res = flow_mod.daily_news_ingest_and_clean_flow(use_kafka=True)

        self.assertEqual(
            call_order,
            [
                "scrape",
                "publish_raw",
                "consume_raw_clean",
                "consume_cleaned",
                "polars",
                "postgres",
                "elasticsearch",
            ],
        )
        self.assertEqual(res["kafka_cleaner"]["cleaned_ok"], 2)
        self.assertEqual(res["kafka_cleaned_consumer"]["valid_articles"], 2)
        self.assertEqual(len(_STUB_RECORDED["artifacts"]), 1)
        self.assertIn("Kafka `cleaned.articles`", _STUB_RECORDED["artifacts"][0]["markdown"])

    def test_consume_raw_task_raises_when_dlq_ratio_exceeds_threshold(self) -> None:
        with patch.object(
            flow_mod,
            "consume_and_clean",
            return_value={"consumed": 4, "cleaned_ok": 2, "skipped": 0, "dlq_sent": 2, "errors": 0},
        ):
            with self.assertRaises(RuntimeError) as ctx:
                flow_mod.consume_raw_and_clean_kafka_task(
                    bootstrap_servers="fake:9092",
                    max_dlq_ratio=0.25,
                )
        self.assertIn("DLQ ratio", str(ctx.exception))

    def test_consume_raw_task_raises_on_uncommitted_errors(self) -> None:
        with patch.object(
            flow_mod,
            "consume_and_clean",
            return_value={"consumed": 2, "cleaned_ok": 1, "skipped": 0, "dlq_sent": 0, "errors": 1},
        ):
            with self.assertRaises(RuntimeError) as ctx:
                flow_mod.consume_raw_and_clean_kafka_task(bootstrap_servers="fake:9092")
        self.assertIn("uncommitted", str(ctx.exception))

    def test_tasks_have_retries_timeouts_and_failure_hooks_configured(self) -> None:
        self.assertGreaterEqual(flow_mod.scrape_news_task.task_config["retries"], 2)
        self.assertGreaterEqual(flow_mod.consume_raw_and_clean_kafka_task.task_config["retries"], 2)
        self.assertIn("timeout_seconds", flow_mod.consume_raw_and_clean_kafka_task.task_config)
        self.assertTrue(flow_mod.consume_raw_and_clean_kafka_task.task_config["on_failure"])


if __name__ == "__main__":
    unittest.main()
