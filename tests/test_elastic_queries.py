"""Unit tests for the documented Elasticsearch query catalog and CLI runner."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock

from storage.elastic.queries.catalog import (
    QUERY_CATALOG,
    build_q1_bool_completa,
    build_q2_fuzzy_highlight,
    build_q3_phrase_slop,
    build_q4_aggs_media_topic,
    build_q5_aggs_daily_media,
    build_q6_text_paginated_optimized,
    get_query_definition,
)
from storage.elastic.queries.runner import format_devtools_block, main, run_queries
from storage.elastic.sync import DEFAULT_MAPPING_PATH, ElasticConfig


class QueryCatalogDSLTests(unittest.TestCase):
    def test_catalog_contains_six_documented_queries(self) -> None:
        expected_ids = {
            "Q1_bool_completa",
            "Q2_fuzzy_highlight",
            "Q3_phrase_slop",
            "Q4_aggs_media_topic",
            "Q5_aggs_daily_media",
            "Q6_text_paginated_optimized",
        }
        self.assertEqual(set(QUERY_CATALOG.keys()), expected_ids)
        for qid, qdef in QUERY_CATALOG.items():
            self.assertTrue(qdef.question.strip(), qid)
            self.assertTrue(qdef.optimization_notes.strip(), qid)
            self.assertGreaterEqual(len(qdef.techniques), 3, qid)

    def test_all_referenced_fields_exist_in_mapping(self) -> None:
        mapping = json.loads(DEFAULT_MAPPING_PATH.read_text(encoding="utf-8"))
        mapping_fields = set(mapping["properties"].keys())
        self.assertIn("embedding", mapping_fields)
        self.assertIn("published_at", mapping_fields)
        self.assertIn("chunk_text", mapping_fields)

        for qdef in QUERY_CATALOG.values():
            body = qdef.build()
            src = body.get("_source") or {}
            for inc in src.get("includes", []):
                self.assertIn(inc, mapping_fields)
            for exc in src.get("excludes", []):
                self.assertIn(exc, mapping_fields)

    def test_q1_bool_uses_all_four_clauses_and_cached_filters(self) -> None:
        body = build_q1_bool_completa()
        bool_q = body["query"]["bool"]
        self.assertIn("must", bool_q)
        self.assertIn("should", bool_q)
        self.assertIn("filter", bool_q)
        self.assertIn("must_not", bool_q)
        self.assertIn("embedding", body["_source"]["excludes"])

        filter_keys = {next(iter(item.keys())) for item in bool_q["filter"]}
        self.assertEqual(filter_keys, {"terms", "range"})
        self.assertEqual(bool_q["must_not"][0]["term"]["topic"], "opinion")

    def test_q2_fuzzy_and_highlight_structure(self) -> None:
        body = build_q2_fuzzy_highlight(query_text="inflaccion")
        mm = body["query"]["bool"]["must"][0]["multi_match"]
        self.assertEqual(mm["query"], "inflaccion")
        self.assertEqual(mm["fuzziness"], "AUTO")
        self.assertEqual(mm["fields"], ["title^2", "chunk_text"])
        self.assertIn("chunk_text", body["highlight"]["fields"])
        self.assertIn("title", body["highlight"]["fields"])
        self.assertIn("embedding", body["_source"]["excludes"])

    def test_q3_match_phrase_slop(self) -> None:
        body = build_q3_phrase_slop(phrase="salario minimo interprofesional", slop=4)
        mp = body["query"]["match_phrase"]["chunk_text"]
        self.assertEqual(mp["query"], "salario minimo interprofesional")
        self.assertEqual(mp["slop"], 4)
        self.assertIn("embedding", body["_source"]["excludes"])

    def test_q4_nested_aggs_media_topic_with_metrics(self) -> None:
        body = build_q4_aggs_media_topic()
        self.assertEqual(body["size"], 0)
        by_media = body["aggs"]["by_media"]
        self.assertEqual(by_media["terms"]["field"], "media")
        self.assertEqual(by_media["aggs"]["unique_articles"]["cardinality"]["field"], "article_id")
        self.assertEqual(by_media["aggs"]["avg_word_count"]["avg"]["field"], "word_count")
        by_topic = by_media["aggs"]["by_topic"]
        self.assertEqual(by_topic["terms"]["field"], "topic")
        self.assertEqual(by_topic["aggs"]["word_stats"]["stats"]["field"], "word_count")

    def test_q5_daily_date_histogram_and_media_sub_aggs(self) -> None:
        body = build_q5_aggs_daily_media(published_since="now-7d/d")
        self.assertEqual(body["size"], 0)
        self.assertEqual(
            body["query"]["bool"]["filter"][0]["range"]["published_at"]["gte"],
            "now-7d/d",
        )
        daily = body["aggs"]["daily"]
        self.assertEqual(daily["date_histogram"]["field"], "published_at")
        self.assertEqual(daily["date_histogram"]["calendar_interval"], "day")
        self.assertEqual(daily["aggs"]["by_media"]["terms"]["field"], "media")

    def test_q6_pagination_from_size_and_search_after_mutual_exclusion(self) -> None:
        page_body = build_q6_text_paginated_optimized(page=3, page_size=5)
        self.assertEqual(page_body["from"], 10)
        self.assertEqual(page_body["size"], 5)
        self.assertNotIn("search_after", page_body)
        self.assertIn("embedding", page_body["_source"]["excludes"])

        cursor_body = build_q6_text_paginated_optimized(
            page=3,
            page_size=5,
            search_after=["2026-12-10T10:00:00Z", "art-1:0"],
        )
        self.assertNotIn("from", cursor_body)
        self.assertEqual(cursor_body["search_after"], ["2026-12-10T10:00:00Z", "art-1:0"])


class QueryInterpretersAndRunnerTests(unittest.TestCase):
    def _mock_responses(self, **kwargs: object) -> dict[str, object]:
        if "aggs" in kwargs and "by_media" in kwargs["aggs"]:  # type: ignore[operator]
            return {
                "took": 7,
                "hits": {"total": {"value": 21905}, "hits": []},
                "aggregations": {
                    "by_media": {
                        "buckets": [
                            {
                                "key": "larazon",
                                "doc_count": 3200,
                                "unique_articles": {"value": 1500},
                                "avg_word_count": {"value": 210.4},
                                "by_topic": {
                                    "buckets": [
                                        {
                                            "key": "politica_nacional",
                                            "doc_count": 1800,
                                            "unique_articles": {"value": 800},
                                            "word_stats": {"avg": 215.2},
                                        }
                                    ]
                                },
                            }
                        ]
                    }
                },
            }
        if "aggs" in kwargs and "daily" in kwargs["aggs"]:  # type: ignore[operator]
            return {
                "took": 5,
                "hits": {"total": {"value": 1200}, "hits": []},
                "aggregations": {
                    "daily": {
                        "buckets": [
                            {
                                "key_as_string": "2026-12-10T00:00:00.000Z",
                                "doc_count": 410,
                                "unique_articles": {"value": 190},
                                "by_media": {
                                    "buckets": [
                                        {
                                            "key": "elpais",
                                            "doc_count": 80,
                                            "unique_articles": {"value": 35},
                                        }
                                    ]
                                },
                            }
                        ]
                    }
                },
            }
        return {
            "took": 4,
            "hits": {
                "total": {"value": 12},
                "hits": [
                    {
                        "_id": "art-1:0:v1",
                        "_score": 5.2,
                        "_source": {
                            "article_id": "art-1",
                            "chunk_id": "art-1:0",
                            "media": "elpais",
                            "topic": "economia",
                            "title": "Nueva medida sobre vivienda e inflación",
                            "published_at": "2026-12-10T09:00:00Z",
                            "url": "https://elpais.com/economia/vivienda.html",
                        },
                        "sort": ["2026-12-10T09:00:00Z", "art-1:0"],
                        "highlight": {"chunk_text": ["El precio de la **vivienda** y el alquiler..."]},
                    }
                ],
            },
        }

    def test_run_queries_and_save_markdown_report_without_leaking_secrets(self) -> None:
        mock_es = MagicMock()
        mock_es.search.side_effect = lambda index, **kwargs: self._mock_responses(**kwargs)
        cfg = ElasticConfig(
            hosts=("https://127.0.0.1:9200",),
            index_name="egia-articles-chunks",
            api_key="super-secret-api-key-never-print",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            report_path = Path(tmpdir) / "report.md"
            buf = io.StringIO()
            with redirect_stdout(buf):
                exit_code = main(
                    ["--all", "--save-report", str(report_path)],
                    es_client=mock_es,
                    es_config=cfg,
                )

            self.assertEqual(exit_code, 0)
            self.assertEqual(mock_es.search.call_count, 6)
            stdout_text = buf.getvalue()
            report_text = report_path.read_text(encoding="utf-8")

            self.assertIn("Q1_bool_completa", report_text)
            self.assertIn("Q4_aggs_media_topic", report_text)
            self.assertIn("larazon", report_text)
            self.assertNotIn("super-secret-api-key-never-print", stdout_text)
            self.assertNotIn("super-secret-api-key-never-print", report_text)

    def test_export_devtools_and_list_do_not_call_elasticsearch(self) -> None:
        mock_es = MagicMock()
        cfg = ElasticConfig(index_name="egia-articles-chunks")

        buf_list = io.StringIO()
        with redirect_stdout(buf_list):
            rc_list = main(["--list"], es_client=mock_es, es_config=cfg)
        self.assertEqual(rc_list, 0)
        self.assertIn("Q1_bool_completa", buf_list.getvalue())

        buf_dev = io.StringIO()
        with redirect_stdout(buf_dev):
            rc_dev = main(
                ["--export-devtools", "--query", "Q3_phrase_slop"],
                es_client=mock_es,
                es_config=cfg,
            )
        self.assertEqual(rc_dev, 0)
        self.assertIn("GET egia-articles-chunks/_search", buf_dev.getvalue())
        self.assertIn('"slop": 3', buf_dev.getvalue())
        mock_es.search.assert_not_called()

    def test_q6_interpreter_extracts_next_search_after_cursor(self) -> None:
        mock_es = MagicMock()
        mock_es.search.side_effect = lambda index, **kwargs: self._mock_responses(**kwargs)
        results = run_queries(
            ["Q6_text_paginated_optimized"],
            index_name="egia-articles-chunks",
            es_client=mock_es,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(
            results[0]["interpretation"]["next_search_after"],
            ["2026-12-10T09:00:00Z", "art-1:0"],
        )

    def test_unknown_query_id_raises_and_devtools_helper_formats_index(self) -> None:
        with self.assertRaises(KeyError):
            get_query_definition("Q99_missing")
        block = format_devtools_block(
            get_query_definition("Q2_fuzzy_highlight"),
            index_name="custom-index",
        )
        self.assertTrue(block.splitlines()[1].startswith("GET custom-index/_search"))


if __name__ == "__main__":
    unittest.main()
