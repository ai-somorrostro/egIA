"""Clean article Markdown and create token-budgeted, traceable chunks."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from hashlib import sha256
from typing import Callable, Sequence


@dataclass(frozen=True)
class TokenizerBudget:
    name: str
    count_tokens: Callable[[str], int]
    document_prefix: str = ""

    def count(self, text: str) -> int:
        return self.count_tokens(self.document_prefix + text)


def _front_matter(markdown: str) -> tuple[str | None, str]:
    lines = markdown.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return None, markdown

    title = None
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return title, "\n".join(lines[index + 1 :])
        match = re.match(r"^title:\s*(.*)$", line, re.IGNORECASE)
        if match:
            title = match.group(1).strip()
            if len(title) >= 2 and title[0] == title[-1] and title[0] in {"'", '"'}:
                title = title[1:-1]
    return None, markdown


def clean_markdown(markdown: str) -> str:
    title, body = _front_matter(markdown)
    body = re.sub(r"(?is)<!--.*?-->", " ", body)
    body = re.sub(r"(?is)<(?:video|audio)\b[^>]*>.*?</(?:video|audio)\s*>", " ", body)
    body = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", body)
    body = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", body)
    body = re.sub(r"(?is)<(?:img|source)\b[^>]*>", " ", body)
    body = re.sub(r"<[^>]+>", " ", body)
    body = html.unescape(body)

    paragraphs = []
    for line in body.splitlines():
        line = line.strip()
        if not line or re.fullmatch(r"Publicidad", line, re.IGNORECASE):
            continue
        if re.fullmatch(r"[-*_]{3,}", line):
            continue
        line = re.sub(r"^#{1,6}\s+", "", line)
        line = re.sub(r"^>\s?", "", line)
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            paragraphs.append(line)

    cleaned_body = "\n\n".join(paragraphs)
    cleaned_title = title.strip() if title else ""
    if cleaned_title:
        return f"{cleaned_title}\n\n{cleaned_body}".strip()
    return cleaned_body


def _token_counts(text: str, tokenizers: Sequence[TokenizerBudget]) -> dict[str, int]:
    counts = {}
    for tokenizer in tokenizers:
        count = tokenizer.count(text)
        if not isinstance(count, int) or count < 0:
            raise ValueError(
                f"Tokenizer {tokenizer.name!r} returned an invalid token count"
            )
        counts[tokenizer.name] = count
    return counts


def chunk_article(
    article_id: str,
    text: str,
    tokenizers: Sequence[TokenizerBudget],
    max_tokens: int,
) -> list[dict[str, object]]:
    if not article_id:
        raise ValueError("article_id must not be empty")
    if not text.strip():
        raise ValueError("Article text must not be empty")
    if max_tokens < 1:
        raise ValueError("max_tokens must be positive")
    if not tokenizers:
        raise ValueError("At least one tokenizer budget is required")
    if len({tokenizer.name for tokenizer in tokenizers}) != len(tokenizers):
        raise ValueError("Tokenizer names must be unique")

    ordered_tokenizers = sorted(tokenizers, key=lambda tokenizer: tokenizer.name)

    def fits(candidate: str) -> bool:
        return all(
            tokenizer.count(candidate) <= max_tokens
            for tokenizer in ordered_tokenizers
        )

    words = list(re.finditer(r"\S+", text))
    chunks: list[str] = []
    start = 0
    while start < len(words):
        low = start
        high = len(words)
        best_end = start
        while low < high:
            middle = (low + high) // 2
            candidate = text[words[start].start() : words[middle].end()].strip()
            if fits(candidate):
                best_end = middle + 1
                low = middle + 1
            else:
                high = middle
        if best_end == start:
            raise ValueError("A single word exceeds a tokenizer's token budget")

        # Token counts can shift slightly at word boundaries; extend while a
        # nearby next word still fits instead of assuming exact additivity.
        while best_end < len(words):
            candidate = text[words[start].start() : words[best_end].end()].strip()
            if not fits(candidate):
                break
            best_end += 1
        chunks.append(text[words[start].start() : words[best_end - 1].end()].strip())
        start = best_end

    result = []
    for index, chunk_text in enumerate(chunks):
        token_counts = _token_counts(chunk_text, ordered_tokenizers)
        chunk_digest = sha256(
            f"{article_id}\0{index}\0{chunk_text}".encode("utf-8")
        ).hexdigest()
        result.append(
            {
                "chunk_id": f"sha256:{chunk_digest}",
                "article_id": article_id,
                "index": index,
                "text": chunk_text,
                "token_counts": token_counts,
            }
        )
    return result


def aggregate_chunk_scores(
    chunks: Sequence[dict[str, object]], scores: dict[str, float]
) -> dict[str, float]:
    chunk_ids: set[str] = set()
    article_scores: dict[str, float] = {}
    for chunk in chunks:
        chunk_id = chunk.get("chunk_id")
        article_id = chunk.get("article_id")
        if not isinstance(chunk_id, str) or not isinstance(article_id, str):
            raise ValueError("Each chunk must have string chunk_id and article_id")
        if chunk_id in chunk_ids:
            raise ValueError(f"Duplicate chunk id: {chunk_id}")
        chunk_ids.add(chunk_id)
        if chunk_id not in scores:
            raise ValueError(f"Missing score for chunk: {chunk_id}")
        score = scores[chunk_id]
        if not isinstance(score, (int, float)):
            raise ValueError(f"Invalid score for chunk: {chunk_id}")
        article_scores[article_id] = max(article_scores.get(article_id, score), score)

    unknown_scores = set(scores) - chunk_ids
    if unknown_scores:
        raise ValueError(f"Scores reference unknown chunks: {sorted(unknown_scores)}")
    return dict(sorted(article_scores.items()))
