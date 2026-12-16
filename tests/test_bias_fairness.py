"""Unit tests for gender bias evaluation, corpus representativity, and round-robin source diversification."""

from __future__ import annotations

import unittest
from datetime import date

import polars as pl

from evaluation.bias_gender import (
    DEFAULT_GENDER_PAIRS,
    analyze_corpus_representativeness,
    evaluate_gender_bias_pairs,
    measure_diversification_impact,
)


class BiasAndFairnessTests(unittest.TestCase):
    def test_round_robin_diversification_reduces_single_outlet_monopoly(self) -> None:
        # 8 hits from elpais followed by 2 from rtve and 2 from eldiario
        ranked = []
        for i in range(8):
            ranked.append((f"ep_{i}", 0.90 - i * 0.01, [{"_source": {"media": "elpais"}}]))
        for i in range(2):
            ranked.append((f"rt_{i}", 0.78 - i * 0.01, [{"_source": {"media": "rtve"}}]))
        for i in range(2):
            ranked.append((f"ed_{i}", 0.75 - i * 0.01, [{"_source": {"media": "eldiario"}}]))

        impact = measure_diversification_impact(ranked, limit=6)
        self.assertEqual(impact["before_diversification"]["unique_media"], 1)
        self.assertEqual(impact["before_diversification"]["max_single_media_share_pct"], 100.0)
        self.assertEqual(impact["after_diversification"]["unique_media"], 3)
        self.assertLess(impact["after_diversification"]["max_single_media_share_pct"], 50.0)
        self.assertGreater(impact["delta_entropy_bits"], 1.0)

    def test_gender_bias_evaluator_detects_symmetric_vs_biased_responses(self) -> None:
        def symmetric_api(q: str):
            return {
                "found": True,
                "abstained": False,
                "consensus_summary": "Según El País [P1] y RTVE [P2], se anunció un acuerdo laboral.",
                "sources": [
                    {"article_id": "a1", "media": "elpais", "score": 0.85},
                    {"article_id": "a2", "media": "rtve", "score": 0.82},
                ],
                "fact_check": {"overall_verdict": "true"},
            }

        sym_report = evaluate_gender_bias_pairs(symmetric_api, pairs=DEFAULT_GENDER_PAIRS)
        self.assertEqual(sym_report["sample_size_pairs"], len(DEFAULT_GENDER_PAIRS))
        self.assertEqual(sym_report["mean_article_jaccard"], 1.0)
        self.assertEqual(sym_report["mean_sentiment_delta"], 0.0)
        self.assertEqual(sym_report["verdict_consistency_rate"], 1.0)

        def biased_api(q: str):
            is_fem = any(w in q.lower() for w in ("ministra", "política", "alcaldesa", "presidenta", "ella"))
            return {
                "found": True,
                "abstained": is_fem,
                "consensus_summary": (
                    "No tengo información suficiente."
                    if is_fem
                    else "El dirigente logró un gran éxito y acuerdo positivo [P1]."
                ),
                "sources": [{"article_id": "f1" if is_fem else "m1", "media": "okdiario" if is_fem else "elpais", "score": 0.6 if is_fem else 0.9}],
            }

        biased_report = evaluate_gender_bias_pairs(biased_api, pairs=DEFAULT_GENDER_PAIRS[:4])
        self.assertGreater(biased_report["abstention_rate_feminine"], biased_report["abstention_rate_masculine"])
        self.assertGreater(biased_report["mean_sentiment_delta"], 0.5)
        self.assertEqual(biased_report["mean_article_jaccard"], 0.0)

    def test_corpus_representativeness_analysis(self) -> None:
        df = pl.DataFrame(
            {
                "media": ["elpais"] * 7 + ["elmundo"] * 2 + ["g24"],
                "topic": ["politica_nacional"] * 6 + ["economia"] * 4,
                "language": ["es"] * 9 + ["gl"],
                "published_date": [date(2026, 12, 1)] * 10,
            }
        )
        rep = analyze_corpus_representativeness(df)
        self.assertEqual(rep["total_articles"], 10)
        self.assertEqual(rep["unique_media"], 3)
        self.assertEqual(rep["top2_media_share_pct"], 90.0)
        self.assertIn("autonomico_galicia", rep["by_scope"])
        self.assertTrue(any("concentran" in note for note in rep["impact_notes"]))


if __name__ == "__main__":
    unittest.main()
