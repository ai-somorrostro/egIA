"""Markdown-aware hierarchical + recursive chunker for egIA news articles.

Splits cleaned Markdown articles first by Markdown headings (``#``..``######``)
and paragraph boundaries, then applies a bounded word-budget splitter with
configurable sentence/paragraph-aligned overlap. Each chunk preserves clean
``chunk_text`` for BM25/RAG display alongside contextualized ``embedding_text``
prefixed with the article title (and section heading when distinct).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")
_WORD_RE = re.compile(r"\S+")


@dataclass(frozen=True, slots=True)
class ArticleChunk:
    """Single chunk derived from a cleaned egIA news article."""

    article_id: str
    chunk_id: str
    chunk_index: int
    heading: str
    chunk_text: str
    embedding_text: str
    word_count: int
    char_count: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize chunk fields as a plain dictionary."""
        return {
            "article_id": self.article_id,
            "chunk_id": self.chunk_id,
            "chunk_index": self.chunk_index,
            "heading": self.heading,
            "chunk_text": self.chunk_text,
            "embedding_text": self.embedding_text,
            "word_count": self.word_count,
            "char_count": self.char_count,
        }


def _count_words(text: str) -> int:
    return len(_WORD_RE.findall(text))


def _strip_frontmatter(markdown: str) -> str:
    lines = markdown.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return markdown
    for idx, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return "\n".join(lines[idx + 1 :])
    return markdown


def _split_markdown_sections(body: str) -> list[tuple[str, list[str]]]:
    """Split Markdown body into ``(heading, paragraphs)`` sections."""
    sections: list[tuple[str, list[str]]] = []
    current_heading = ""
    current_lines: list[str] = []

    def _flush() -> None:
        raw_block = "\n".join(current_lines).strip()
        if not raw_block and not current_heading:
            return
        paragraphs = [
            re.sub(r"\s+", " ", p).strip()
            for p in re.split(r"\n\s*\n+", raw_block)
            if p.strip()
        ]
        if paragraphs or current_heading:
            sections.append((current_heading, paragraphs))

    for line in body.splitlines():
        stripped = line.strip()
        heading_match = _HEADING_RE.match(stripped)
        if heading_match:
            _flush()
            current_heading = re.sub(r"\s+", " ", heading_match.group(2)).strip()
            current_lines = []
        else:
            current_lines.append(line)

    _flush()
    return sections


def _split_oversized_paragraph(paragraph: str, max_words: int) -> list[str]:
    """Split an oversized paragraph along sentence boundaries, falling back to words."""
    if _count_words(paragraph) <= max_words:
        return [paragraph]

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(paragraph) if s.strip()]
    if len(sentences) <= 1:
        words = _WORD_RE.findall(paragraph)
        return [
            " ".join(words[i : i + max_words])
            for i in range(0, len(words), max_words)
        ]

    parts: list[str] = []
    current: list[str] = []
    current_words = 0

    for sentence in sentences:
        s_words = _count_words(sentence)
        if s_words > max_words:
            if current:
                parts.append(" ".join(current))
                current = []
                current_words = 0
            words = _WORD_RE.findall(sentence)
            for i in range(0, len(words), max_words):
                parts.append(" ".join(words[i : i + max_words]))
            continue

        if current and current_words + s_words > max_words:
            parts.append(" ".join(current))
            current = [sentence]
            current_words = s_words
        else:
            current.append(sentence)
            current_words += s_words

    if current:
        parts.append(" ".join(current))
    return parts


def _tail_overlap_units(units: list[str], overlap_words: int) -> list[str]:
    """Select trailing units (or sentence tail) totaling roughly ``overlap_words``."""
    if overlap_words <= 0 or not units:
        return []

    selected: list[str] = []
    total = 0
    for unit in reversed(units):
        u_words = _count_words(unit)
        if total + u_words <= overlap_words or not selected:
            if u_words > overlap_words and not selected:
                # Take the trailing sentences or words of a long paragraph
                sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(unit) if s.strip()]
                tail_parts: list[str] = []
                tail_count = 0
                for sent in reversed(sentences):
                    sw = _count_words(sent)
                    if tail_count + sw <= overlap_words or not tail_parts:
                        if sw > overlap_words and not tail_parts:
                            words = _WORD_RE.findall(sent)
                            tail_parts.append(" ".join(words[-overlap_words:]))
                            tail_count = len(words[-overlap_words:])
                        else:
                            tail_parts.append(sent)
                            tail_count += sw
                    else:
                        break
                selected.append(" ".join(reversed(tail_parts)))
                break
            selected.append(unit)
            total += u_words
            if total >= overlap_words:
                break
        else:
            break
    return list(reversed(selected))


def _build_embedding_text(title: str, heading: str, chunk_text: str) -> str:
    clean_title = title.strip()
    clean_heading = heading.strip()
    prefix_parts: list[str] = []
    if clean_title and clean_title.lower() not in chunk_text[: len(clean_title) + 12].lower():
        prefix_parts.append(clean_title)
    if (
        clean_heading
        and clean_heading.lower() != clean_title.lower()
        and clean_heading.lower() not in chunk_text[: len(clean_heading) + 12].lower()
    ):
        prefix_parts.append(clean_heading)

    if not prefix_parts:
        return chunk_text
    return f"{' — '.join(prefix_parts)}\n\n{chunk_text}"


def chunk_markdown_article(
    article_id: str,
    body: str,
    *,
    title: str = "",
    max_words: int = 300,
    overlap_words: int = 45,
    min_chunk_words: int = 20,
) -> list[ArticleChunk]:
    """Chunk a cleaned Markdown news article into overlapping semantic segments.

    Args:
        article_id: Unique stable article identifier.
        body: Cleaned Markdown body (YAML frontmatter is stripped if present).
        title: Article headline used to contextualize chunks during embedding.
        max_words: Soft upper word budget per chunk (~300 words ~= 400 tokens).
        overlap_words: Target trailing overlap carried into the next chunk (~15%).
        min_chunk_words: Minimum words required to emit an extra trailing chunk;
            tiny remainders are merged into the previous chunk when possible.
    """
    if not article_id or not article_id.strip():
        raise ValueError("article_id must not be empty")
    if max_words < 20:
        raise ValueError("max_words must be at least 20")
    if overlap_words < 0 or overlap_words >= max_words:
        raise ValueError("overlap_words must satisfy 0 <= overlap_words < max_words")

    clean_body = _strip_frontmatter(body or "").strip()
    if not clean_body:
        return []

    sections = _split_markdown_sections(clean_body)
    if not sections:
        return []

    # Build atomic units preserving section headings as natural boundaries
    units: list[tuple[str, str]] = []
    for heading, paragraphs in sections:
        if not paragraphs and heading:
            units.append((heading, heading))
            continue
        for idx, para in enumerate(paragraphs):
            text_unit = f"{heading}\n\n{para}" if (idx == 0 and heading and heading.lower() != title.strip().lower()) else para
            for piece in _split_oversized_paragraph(text_unit, max_words=max_words):
                units.append((heading, piece))

    if not units:
        return []

    # Fast path: entire article fits in a single chunk
    full_text = "\n\n".join(piece for _, piece in units).strip()
    full_words = _count_words(full_text)
    if full_words <= max_words:
        first_heading = units[0][0]
        return [
            ArticleChunk(
                article_id=article_id,
                chunk_id=f"{article_id}:0",
                chunk_index=0,
                heading=first_heading,
                chunk_text=full_text,
                embedding_text=_build_embedding_text(title, first_heading, full_text),
                word_count=full_words,
                char_count=len(full_text),
            )
        ]

    raw_chunks: list[tuple[str, list[str]]] = []
    current_units: list[str] = []
    current_heading = units[0][0]
    current_words = 0

    for heading, piece in units:
        piece_words = _count_words(piece)
        if current_units and current_words + piece_words > max_words:
            if current_words < min_chunk_words:
                combined = "\n\n".join(current_units + [piece])
                re_split = _split_oversized_paragraph(combined, max_words=max_words)
                if len(re_split) >= 2:
                    raw_chunks.append((current_heading, [re_split[0]]))
                    remainder = re_split[1:]
                    overlap = _tail_overlap_units([re_split[0]], overlap_words)
                    current_units = (overlap + remainder) if (sum(_count_words(u) for u in overlap) + sum(_count_words(r) for r in remainder) <= max_words) else remainder
                    current_words = sum(_count_words(u) for u in current_units)
                    current_heading = heading or current_heading
                    continue

            raw_chunks.append((current_heading, list(current_units)))
            overlap = _tail_overlap_units(current_units, overlap_words)
            overlap_word_count = sum(_count_words(u) for u in overlap)
            if overlap and overlap_word_count + piece_words <= max_words:
                current_units = overlap + [piece]
                current_words = overlap_word_count + piece_words
            else:
                current_units = [piece]
                current_words = piece_words
            current_heading = heading or current_heading
        else:
            if not current_units:
                current_heading = heading
            current_units.append(piece)
            current_words += piece_words

    if current_units:
        trailing_text = "\n\n".join(current_units).strip()
        if (
            raw_chunks
            and _count_words(trailing_text) < min_chunk_words
            and len(current_units) == 1
        ):
            # Merge tiny orphan tail into the previous chunk if not already present
            prev_heading, prev_units = raw_chunks[-1]
            if current_units[0] not in prev_units:
                raw_chunks[-1] = (prev_heading, prev_units + current_units)
        else:
            raw_chunks.append((current_heading, current_units))

    results: list[ArticleChunk] = []
    for idx, (heading, chunk_units) in enumerate(raw_chunks):
        chunk_text = "\n\n".join(chunk_units).strip()
        w_count = _count_words(chunk_text)
        results.append(
            ArticleChunk(
                article_id=article_id,
                chunk_id=f"{article_id}:{idx}",
                chunk_index=idx,
                heading=heading,
                chunk_text=chunk_text,
                embedding_text=_build_embedding_text(title, heading, chunk_text),
                word_count=w_count,
                char_count=len(chunk_text),
            )
        )
    return results
