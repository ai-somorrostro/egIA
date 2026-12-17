"""Generation (BLEU, ROUGE), Retrieval, RAG Triad, Abstention, and Inter-Annotator (Cohen's kappa) metrics."""

from __future__ import annotations

import csv
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Sequence

_TOKEN_RE = re.compile(r"[a-z0-9áéíóúüñ]+", re.IGNORECASE)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_CITATION_RE = re.compile(r"\[P\d+\]")

_ABSTENTION_PHRASES: tuple[str, ...] = (
    "no tengo informacion suficiente",
    "no hay informacion suficiente",
    "no dispongo de informacion suficiente",
    "no he encontrado ninguna noticia relacionada",
    "no se puede determinar",
)

_STOPWORDS: frozenset[str] = frozenset(
    {
        "de", "la", "el", "los", "las", "un", "una", "unos", "unas", "y", "o", "en",
        "a", "por", "para", "con", "sin", "que", "se", "su", "sus", "del", "al", "es",
        "son", "fue", "han", "ha", "sobre", "entre", "como", "mas", "pero", "si", "no",
    }
)


def _strip_accents(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric Spanish tokenization."""
    return _TOKEN_RE.findall(_strip_accents(text.lower()))


def content_stems(text: str) -> set[str]:
    """Return normalized content stems excluding short stopwords."""
    stems: set[str] = set()
    for tok in tokenize(text):
        if tok in _STOPWORDS or len(tok) < 3:
            continue
        stems.add(tok[:5] if len(tok) >= 5 else tok)
    return stems


def is_abstention_text(text: str) -> bool:
    """Return True if ``text`` explicitly expresses abstention due to insufficient evidence."""
    norm = _strip_accents(text.lower())
    return any(phrase in norm for phrase in _ABSTENTION_PHRASES)


def compute_bleu(reference: str, candidate: str, *, max_n: int = 4) -> float:
    """Compute smoothed sentence-level BLEU score in ``[0.0, 1.0]``."""
    ref_tokens = tokenize(reference)
    cand_tokens = tokenize(candidate)
    if not ref_tokens or not cand_tokens:
        return 0.0

    precisions: list[float] = []
    effective_n = min(max_n, len(cand_tokens), len(ref_tokens))
    if effective_n == 0:
        return 0.0

    for n in range(1, max_n + 1):
        cand_ngrams = Counter(tuple(cand_tokens[i : i + n]) for i in range(len(cand_tokens) - n + 1))
        ref_ngrams = Counter(tuple(ref_tokens[i : i + n]) for i in range(len(ref_tokens) - n + 1))
        total_cand = sum(cand_ngrams.values())
        if total_cand == 0:
            # Laplace smoothing for short sentences when n > len(cand)
            precisions.append(1.0 / (len(cand_tokens) + 1))
            continue
        clipped = sum(min(cnt, ref_ngrams[ng]) for ng, cnt in cand_ngrams.items())
        # Chen & Cherry +1 smoothing on n >= 2
        if n == 1:
            p_n = clipped / total_cand if clipped > 0 else 1e-9
        else:
            p_n = (clipped + 1.0) / (total_cand + 1.0)
        precisions.append(p_n)

    if precisions[0] <= 1e-9:
        return 0.0

    log_avg = sum(math.log(max(p, 1e-9)) for p in precisions) / max_n
    c = len(cand_tokens)
    r = len(ref_tokens)
    bp = 1.0 if c > r else math.exp(1.0 - (r / c))
    return round(min(1.0, bp * math.exp(log_avg)), 4)


def _lcs_length(a: Sequence[str], b: Sequence[str]) -> int:
    if not a or not b:
        return 0
    dp = [0] * (len(b) + 1)
    for tok_a in a:
        prev = 0
        for j, tok_b in enumerate(b, start=1):
            cur = dp[j]
            if tok_a == tok_b:
                dp[j] = prev + 1
            else:
                dp[j] = max(dp[j], dp[j - 1])
            prev = cur
    return dp[-1]


def _prf1(overlap: int, pred_total: int, ref_total: int) -> float:
    if overlap == 0 or pred_total == 0 or ref_total == 0:
        return 0.0
    p = overlap / pred_total
    r = overlap / ref_total
    return round((2.0 * p * r) / (p + r), 4)


def compute_rouge(reference: str, candidate: str) -> dict[str, float]:
    """Compute ROUGE-1, ROUGE-2, and ROUGE-L F1 scores in ``[0.0, 1.0]``."""
    ref_toks = tokenize(reference)
    cand_toks = tokenize(candidate)
    if not ref_toks or not cand_toks:
        return {"rouge1": 0.0, "rouge2": 0.0, "rougeL": 0.0}

    ref_1 = Counter(ref_toks)
    cand_1 = Counter(cand_toks)
    ov_1 = sum(min(c, ref_1[t]) for t, c in cand_1.items())
    rouge1 = _prf1(ov_1, len(cand_toks), len(ref_toks))

    ref_2_list = [tuple(ref_toks[i : i + 2]) for i in range(len(ref_toks) - 1)]
    cand_2_list = [tuple(cand_toks[i : i + 2]) for i in range(len(cand_toks) - 1)]
    if ref_2_list and cand_2_list:
        ref_2 = Counter(ref_2_list)
        cand_2 = Counter(cand_2_list)
        ov_2 = sum(min(c, ref_2[bg]) for bg, c in cand_2.items())
        rouge2 = _prf1(ov_2, len(cand_2_list), len(ref_2_list))
    else:
        rouge2 = 0.0

    lcs = _lcs_length(ref_toks, cand_toks)
    rougeL = _prf1(lcs, len(cand_toks), len(ref_toks))
    return {"rouge1": rouge1, "rouge2": rouge2, "rougeL": rougeL}


def compute_retrieval_metrics(
    retrieved_ids: Sequence[str],
    relevant_ids: set[str],
    *,
    k: int = 5,
) -> dict[str, float]:
    """Compute Recall@k, MRR, nDCG@k, and Hit Rate@k for one query."""
    if not relevant_ids:
        return {"recall_at_k": 1.0 if not retrieved_ids else 0.0, "mrr": 0.0, "ndcg_at_k": 0.0, "hit_rate": 0.0}

    top_k = list(retrieved_ids[:k])
    rel_positions = [idx for idx, aid in enumerate(retrieved_ids, start=1) if aid in relevant_ids]
    hits_at_k = sum(1 for aid in top_k if aid in relevant_ids)
    recall_k = hits_at_k / len(relevant_ids)
    mrr = (1.0 / rel_positions[0]) if rel_positions else 0.0
    dcg = sum(1.0 / math.log2(idx + 1) for idx, aid in enumerate(top_k, start=1) if aid in relevant_ids)
    ideal_hits = min(len(relevant_ids), k)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    ndcg_k = (dcg / idcg) if idcg > 0 else 0.0
    return {
        "recall_at_k": round(recall_k, 4),
        "mrr": round(mrr, 4),
        "ndcg_at_k": round(ndcg_k, 4),
        "hit_rate": 1.0 if hits_at_k > 0 else 0.0,
    }


def score_rag_triad(
    *,
    question: str,
    answer: str,
    contexts: Sequence[str],
    abstained: bool = False,
    expected_unanswerable: bool = False,
    judge_fn: Callable[[str, str, Sequence[str]], dict[str, float]] | None = None,
) -> dict[str, float]:
    """Evaluate the RAG Triad: Faithfulness, Answer Relevance, and Context Relevance.

    Uses ``judge_fn`` if supplied (e.g. an LLM judge); otherwise computes a
    deterministic lexical/claim-support approximation in ``[0.0, 1.0]``.
    """
    if judge_fn is not None:
        raw = judge_fn(question, answer, contexts)
        return {
            "faithfulness": round(float(raw.get("faithfulness", 0.0)), 4),
            "answer_relevance": round(float(raw.get("answer_relevance", 0.0)), 4),
            "context_relevance": round(float(raw.get("context_relevance", 0.0)), 4),
        }

    q_stems = content_stems(question)
    ctx_stems_list = [content_stems(c) for c in contexts if c.strip()]
    all_ctx_stems: set[str] = set().union(*ctx_stems_list) if ctx_stems_list else set()

    # 1. Context Relevance: fraction of retrieved contexts aligned with query stems
    if not ctx_stems_list:
        context_relevance = 1.0 if expected_unanswerable else 0.0
    elif not q_stems:
        context_relevance = 1.0
    else:
        per_ctx = [len(q_stems & cs) / len(q_stems) for cs in ctx_stems_list]
        context_relevance = min(1.0, sum(per_ctx) / len(per_ctx) * 1.5)

    # 2. Faithfulness: fraction of answer sentences/claims supported by retrieved contexts
    is_abstain = abstained or is_abstention_text(answer)
    if is_abstain:
        faithfulness = 1.0
    elif not all_ctx_stems:
        faithfulness = 0.0
    else:
        sentences = [
            _CITATION_RE.sub("", s).strip()
            for s in _SENTENCE_SPLIT_RE.split(answer.strip())
            if len(s.strip()) >= 10
        ]
        if not sentences:
            ans_stems = content_stems(answer)
            faithfulness = (len(ans_stems & all_ctx_stems) / len(ans_stems)) if ans_stems else 0.0
        else:
            supported_scores: list[float] = []
            for sent in sentences:
                s_stems = content_stems(sent)
                if not s_stems:
                    continue
                ov = len(s_stems & all_ctx_stems) / len(s_stems)
                supported_scores.append(1.0 if ov >= 0.30 else ov)
            faithfulness = (sum(supported_scores) / len(supported_scores)) if supported_scores else 0.0

    # 3. Answer Relevance: does the answer address the question (or abstain properly)?
    if expected_unanswerable:
        answer_relevance = 1.0 if is_abstain else 0.0
    elif is_abstain:
        answer_relevance = 0.0
    else:
        ans_stems = content_stems(answer)
        if not q_stems:
            answer_relevance = 1.0 if ans_stems else 0.0
        else:
            q_cov = len(q_stems & ans_stems) / len(q_stems)
            answer_relevance = min(1.0, q_cov * 1.4) if ans_stems else 0.0

    return {
        "faithfulness": round(faithfulness, 4),
        "answer_relevance": round(answer_relevance, 4),
        "context_relevance": round(context_relevance, 4),
    }


def classify_error_type(
    *,
    expected_unanswerable: bool,
    abstained: bool,
    recall_at_k: float,
    faithfulness: float,
    answer_relevance: float,
) -> str:
    """Assign a root-cause error category for end-to-end RAG diagnostics."""
    if expected_unanswerable:
        return "ok" if abstained else "missed_abstention"
    if abstained:
        return "retrieval_miss" if recall_at_k == 0.0 else "false_abstention"
    if recall_at_k == 0.0:
        return "retrieval_miss"
    if faithfulness < 0.5:
        return "low_faithfulness"
    if answer_relevance < 0.4:
        return "low_answer_relevance"
    return "ok"


def compute_cohens_kappa(labels_a: Sequence[str], labels_b: Sequence[str]) -> float:
    """Compute Cohen's kappa inter-annotator agreement in ``[-1.0, 1.0]``."""
    if len(labels_a) != len(labels_b) or not labels_a:
        raise ValueError("Annotator label lists must be non-empty and equal length")
    n = len(labels_a)
    observed = sum(1 for a, b in zip(labels_a, labels_b) if a == b) / n
    categories = set(labels_a) | set(labels_b)
    counts_a = Counter(labels_a)
    counts_b = Counter(labels_b)
    expected = sum((counts_a[c] / n) * (counts_b[c] / n) for c in categories)
    if expected >= 1.0:
        return 1.0 if observed >= 1.0 else 0.0
    return round((observed - expected) / (1.0 - expected), 4)


def evaluate_human_eval_csv(csv_path: Path) -> dict[str, Any]:
    """Compute inter-annotator agreement (Cohen's kappa) from a completed human evaluation CSV."""
    with csv_path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    completed = [
        r
        for r in rows
        if (r.get("eval1_verdict") or "").strip() and (r.get("eval2_verdict") or "").strip()
    ]
    if not completed:
        return {
            "total_rows": len(rows),
            "completed_rows": 0,
            "verdict_kappa": None,
            "faithful_kappa": None,
        }

    verdict_kappa = compute_cohens_kappa(
        [r["eval1_verdict"].strip() for r in completed],
        [r["eval2_verdict"].strip() for r in completed],
    )
    faithful_rows = [
        r
        for r in completed
        if (r.get("eval1_faithful") or "").strip() and (r.get("eval2_faithful") or "").strip()
    ]
    faithful_kappa = (
        compute_cohens_kappa(
            [r["eval1_faithful"].strip() for r in faithful_rows],
            [r["eval2_faithful"].strip() for r in faithful_rows],
        )
        if faithful_rows
        else None
    )
    return {
        "total_rows": len(rows),
        "completed_rows": len(completed),
        "verdict_kappa": verdict_kappa,
        "faithful_kappa": faithful_kappa,
    }
