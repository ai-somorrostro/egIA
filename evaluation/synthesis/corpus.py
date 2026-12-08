"""Read-only loading of snapshot sources and traceable cleaned passages."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from evaluation.dataset.dates import extract_editorial_dates
from evaluation.dataset.preprocessing import clean_markdown
from evaluation.synthesis.contracts import (
    Dataset,
    Passage,
    canonical_hash,
    relative_source_path,
    text_hash,
)


def _object(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ValueError(f"{field} must be an object with string keys")
    return value


def _string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _strings(value: object, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field} must be a non-empty list")
    result = tuple(_string(item, field) for item in value)
    if tuple(sorted(set(result))) != result:
        raise ValueError(f"{field} must be unique and sorted")
    return result


def _source_name(path: str) -> str:
    parts = relative_source_path(path).parts
    return parts[0] if len(parts) > 1 else "."


@dataclass(frozen=True)
class Article:
    article_id: str
    sha256: str
    source_paths: tuple[str, ...]
    text: str
    editorial_date: str | None
    date_provenance: str | None

    def passage(
        self,
        passage_id: str,
        *,
        start: int = 0,
        end: int | None = None,
        source_path: str | None = None,
    ) -> Passage:
        path = self.source_paths[0] if source_path is None else source_path
        if path not in self.source_paths:
            raise ValueError(f"Passage source is not in article {self.article_id}: {path}")
        stop = len(self.text) if end is None else end
        if (
            isinstance(start, bool)
            or not isinstance(start, int)
            or isinstance(stop, bool)
            or not isinstance(stop, int)
            or not 0 <= start < stop <= len(self.text)
        ):
            raise ValueError("Passage offsets must be within the cleaned article")
        text = self.text[start:stop]
        return Passage(
            passage_id=passage_id,
            article_id=self.article_id,
            source_path=path,
            source=_source_name(path),
            article_sha256=self.sha256,
            text=text,
            text_sha256=text_hash(text),
            start=start,
            end=stop,
            editorial_date=self.editorial_date,
            date_provenance=self.date_provenance,
        )


@dataclass(frozen=True)
class Corpus:
    snapshot_id: str
    articles: dict[str, Article]

    def validate_passage(self, passage: Passage) -> None:
        article = self.articles.get(passage.article_id)
        if article is None:
            raise ValueError(f"Passage article is not in snapshot: {passage.article_id}")
        expected = article.passage(
            passage.passage_id,
            start=passage.start,
            end=passage.end,
            source_path=passage.source_path,
        )
        if expected != passage:
            raise ValueError(f"Passage differs from verified source: {passage.passage_id}")

    def validate_dataset_sources(self, dataset: Dataset) -> None:
        if dataset.snapshot_id != self.snapshot_id:
            raise ValueError("Synthesis dataset snapshot does not match the corpus")
        for passage in dataset.passages:
            self.validate_passage(passage)


def load_corpus(snapshot_path: Path, data_dir: Path) -> Corpus:
    snapshot = _object(json.loads(snapshot_path.read_text(encoding="utf-8")), "snapshot")
    root = data_dir.resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(f"Corpus directory does not exist: {data_dir}")
    records = snapshot.get("articles")
    if not isinstance(records, list) or not records:
        raise ValueError("Snapshot requires a non-empty articles list")
    snapshot_id = _string(snapshot.get("snapshot_id"), "snapshot_id")
    if snapshot_id != f"sha256:{canonical_hash(records)}":
        raise ValueError("Snapshot id does not match its article metadata")
    if (
        isinstance(snapshot.get("article_count"), bool)
        or not isinstance(snapshot.get("article_count"), int)
        or snapshot["article_count"] != len(records)
    ):
        raise ValueError("Snapshot article_count is inconsistent")
    articles: dict[str, Article] = {}
    seen_paths: set[str] = set()
    for raw_record in records:
        record = _object(raw_record, "article record")
        article_id = _string(record.get("id"), "article id")
        digest = _string(record.get("sha256"), "article sha256")
        if article_id != f"sha256:{digest}" or len(digest) != 64 or any(
            character not in "0123456789abcdef" for character in digest
        ):
            raise ValueError(f"Invalid snapshot article id: {article_id}")
        if article_id in articles:
            raise ValueError(f"Duplicate snapshot article: {article_id}")
        paths = _strings(record.get("source_paths"), "source_paths")
        sources = _strings(record.get("sources"), "sources")
        if tuple(sorted({_source_name(path) for path in paths})) != sources:
            raise ValueError(f"Snapshot sources do not match paths: {article_id}")
        dates = _object(record.get("dates"), "article dates")
        editorial = dates.get("editorial")
        editorial_date = None
        date_provenance = None
        if editorial is not None:
            editorial_record = _object(editorial, "editorial date")
            editorial_date = _string(editorial_record.get("normalized"), "editorial normalized date")
            date_provenance = _string(editorial_record.get("provenance"), "editorial provenance")
        text = None
        for relative in paths:
            relative_source_path(relative)
            if relative in seen_paths:
                raise ValueError(f"Source path belongs to multiple articles: {relative}")
            seen_paths.add(relative)
            source = (root / relative).resolve()
            if not source.is_relative_to(root):
                raise ValueError(f"Article source escapes the corpus: {relative}")
            if not source.is_file():
                raise FileNotFoundError(f"Snapshot source file missing: {relative}")
            content = source.read_bytes()
            if hashlib.sha256(content).hexdigest() != digest:
                raise ValueError(f"Source content differs from snapshot: {relative}")
            markdown = content.decode("utf-8")
            if extract_editorial_dates(markdown) != dates:
                raise ValueError(f"Source dates differ from snapshot: {relative}")
            cleaned = clean_markdown(markdown)
            if not cleaned.strip():
                raise ValueError(f"Snapshot source has no cleaned article text: {relative}")
            if text is not None and text != cleaned:
                raise ValueError(f"Duplicate source text differs: {relative}")
            text = cleaned
        if text is None:
            raise ValueError(f"Snapshot article has no source text: {article_id}")
        articles[article_id] = Article(
            article_id=article_id,
            sha256=digest,
            source_paths=paths,
            text=text,
            editorial_date=editorial_date,
            date_provenance=date_provenance,
        )
    return Corpus(snapshot_id=snapshot_id, articles=articles)
