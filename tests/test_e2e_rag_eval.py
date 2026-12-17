"""Unit tests for end-to-end RAG evaluation: BLEU, ROUGE, RAG Triad, Cohen's kappa, and gold dataset."""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from evaluation.e2e.metrics import (
    compute_bleu,
    compute_cohens_kappa,
    compute_retrieval_metrics,
    compute_rouge,
    evaluate_human_eval_csv,
    score_rag_triad,
)
from evaluation.e2e.runner import (
    DEFAULT_GOLD_PATH,
    DEFAULT_HUMAN_EVAL_PATH,
    compare_before_after,
    evaluate_predictions,
    load_gold_dataset,
    save_evaluation_artifacts,
)


class E2ERagEvalTests(unittest.TestCase):
    def test_bleu_and_rouge_scores(self) -> None:
        ref = "El Ministerio prorrogó las ayudas al transporte público hasta junio de 2027."
        exact_bleu = compute_bleu(ref, ref)
        exact_rouge = compute_rouge(ref, ref)
        self.assertGreater(exact_bleu, 0.95)
        self.assertEqual(exact_rouge["rouge1"], 1.0)
        self.assertEqual(exact_rouge["rouge2"], 1.0)
        self.assertEqual(exact_rouge["rougeL"], 1.0)

        partial = "Las ayudas al transporte público continúan hasta junio."
        partial_rouge = compute_rouge(ref, partial)
        self.assertGreater(partial_rouge["rouge1"], 0.5)
        self.assertGreater(partial_rouge["rougeL"], 0.4)

    def test_rag_triad_faithful_vs_hallucinated_and_abstention(self) -> None:
        q = "¿Cuántas personas fueron desalojadas en plaza de Catalunya?"
        ctx = ["La Guardia Urbana desalojó a 295 personas y 150 tiendas de la plaza de Catalunya."]

        faithful = score_rag_triad(
            question=q,
            answer="Fueron desalojadas 295 personas y 150 tiendas en la plaza de Catalunya [P1].",
            contexts=ctx,
        )
        self.assertGreaterEqual(faithful["faithfulness"], 0.85)
        self.assertGreaterEqual(faithful["answer_relevance"], 0.7)
        self.assertGreater(faithful["context_relevance"], 0.5)

        hallucinated = score_rag_triad(
            question=q,
            answer="El presidente brasileño anunció tarifas arancelarias en Tokio para automóviles eléctricos.",
            contexts=ctx,
        )
        self.assertLess(hallucinated["faithfulness"], 0.3)
        self.assertLess(hallucinated["answer_relevance"], 0.3)

        unans = score_rag_triad(
            question="¿Quién ganó la final de la Copa de 2030?",
            answer="No tengo información suficiente en las noticias recopiladas para responder.",
            contexts=[],
            abstained=True,
            expected_unanswerable=True,
        )
        self.assertEqual(unans["faithfulness"], 1.0)
        self.assertEqual(unans["answer_relevance"], 1.0)
        self.assertEqual(unans["context_relevance"], 1.0)

    def test_retrieval_metrics_and_cohens_kappa(self) -> None:
        ret = compute_retrieval_metrics(["a2", "a1", "a3"], {"a1", "a4"}, k=3)
        self.assertEqual(ret["recall_at_k"], 0.5)
        self.assertEqual(ret["mrr"], 0.5)
        self.assertEqual(ret["hit_rate"], 1.0)

        kappa = compute_cohens_kappa(
            ["correcta", "correcta", "parcial", "incorrecta", "correcta", "parcial"],
            ["correcta", "correcta", "parcial", "incorrecta", "parcial", "parcial"],
        )
        self.assertGreater(kappa, 0.65)

        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "human.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=["id", "eval1_verdict", "eval2_verdict", "eval1_faithful", "eval2_faithful"])
                w.writeheader()
                w.writerow({"id": "q01", "eval1_verdict": "correcta", "eval2_verdict": "correcta", "eval1_faithful": "si", "eval2_faithful": "si"})
                w.writerow({"id": "q02", "eval1_verdict": "parcial", "eval2_verdict": "parcial", "eval1_faithful": "si", "eval2_faithful": "si"})
                w.writerow({"id": "q03", "eval1_verdict": "incorrecta", "eval2_verdict": "incorrecta", "eval1_faithful": "no", "eval2_faithful": "no"})
            human_res = evaluate_human_eval_csv(csv_path)
            self.assertEqual(human_res["completed_rows"], 3)
            self.assertEqual(human_res["verdict_kappa"], 1.0)

    def test_gold_dataset_and_human_template_meet_requirements_and_before_after_runs(self) -> None:
        gold = load_gold_dataset(DEFAULT_GOLD_PATH)
        self.assertGreaterEqual(len(gold), 40)
        unanswerable_ratio = sum(1 for item in gold if item["unanswerable"]) / len(gold)
        self.assertAlmostEqual(unanswerable_ratio, 0.2, delta=0.05)

        with DEFAULT_HUMAN_EVAL_PATH.open(encoding="utf-8", newline="") as fh:
            human_rows = list(csv.DictReader(fh))
        self.assertGreaterEqual(len(human_rows), 30)

        # Simulate baseline (no abstention) vs improved (abstention + accurate context)
        baseline_preds = {}
        improved_preds = {}
        for item in gold:
            qid = item["id"]
            if item["unanswerable"]:
                baseline_preds[qid] = {
                    "found": True,
                    "abstained": False,
                    "answer": "Inventando un dato sin respaldo.",
                    "retrieved_article_ids": ["unrelated"],
                    "contexts": ["Texto sin relación con la pregunta."],
                }
                improved_preds[qid] = {
                    "found": False,
                    "abstained": True,
                    "answer": "No tengo información suficiente en las noticias recopiladas.",
                    "retrieved_article_ids": [],
                    "contexts": [],
                }
            else:
                baseline_preds[qid] = {
                    "found": True,
                    "abstained": False,
                    "answer": "Respuesta parcial genérica.",
                    "retrieved_article_ids": list(item.get("relevant_article_ids") or []),
                    "contexts": [item["reference_answer"]],
                }
                improved_preds[qid] = {
                    "found": True,
                    "abstained": False,
                    "answer": item["reference_answer"],
                    "retrieved_article_ids": list(item.get("relevant_article_ids") or []),
                    "contexts": [item["reference_answer"]],
                }

        before_sum = evaluate_predictions(gold, baseline_preds, k=5)
        after_sum = evaluate_predictions(gold, improved_preds, k=5)
        comparison = compare_before_after(before_sum, after_sum)

        self.assertGreater(comparison["generation.rougeL"]["delta"], 0.5)
        self.assertGreater(comparison["rag_triad.faithfulness"]["delta"], 0.0)
        self.assertEqual(after_sum["abstention"]["true_abstention_rate"], 1.0)
        self.assertEqual(after_sum["abstention"]["abstention_accuracy"], 1.0)

        with tempfile.TemporaryDirectory() as tmp:
            csv_p, json_p = save_evaluation_artifacts(after_sum, output_dir=Path(tmp))
            self.assertTrue(csv_p.exists())
            self.assertTrue(json_p.exists())


if __name__ == "__main__":
    unittest.main()
