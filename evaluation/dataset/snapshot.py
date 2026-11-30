"""Create a deterministic manifest of the repository's Markdown corpus."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from evaluation.dataset.dates import extract_editorial_dates


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def build_manifest(
    data_dir: Path, exclusions: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    if not data_dir.is_dir():
        raise NotADirectoryError(f"Corpus directory does not exist: {data_dir}")

    exclusion_reasons: dict[str, str] = {}
    historical_articles: dict[str, dict[str, Any]] = {}
    for exclusion in exclusions or []:
        article_id = exclusion.get("article_id")
        reason = exclusion.get("reason")
        if not isinstance(article_id, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", article_id):
            raise ValueError(f"Invalid excluded article id: {article_id!r}")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"Missing exclusion reason for {article_id}")
        if article_id in exclusion_reasons:
            raise ValueError(f"Duplicate exclusion for {article_id}")
        exclusion_reasons[article_id] = reason
        historical = exclusion.get("historical_article")
        if historical is not None:
            if (
                not isinstance(historical, dict)
                or set(historical) != {"id", "sha256", "sources", "source_paths", "dates"}
                or historical.get("id") != article_id
                or historical.get("sha256") != article_id.removeprefix("sha256:")
                or not isinstance(historical.get("source_paths"), list)
                or not historical["source_paths"]
                or not all(isinstance(path, str) and path for path in historical["source_paths"])
                or not isinstance(historical.get("dates"), dict)
            ):
                raise ValueError(f"Invalid historical article for {article_id}")
            paths = historical["source_paths"]
            if paths != sorted(set(paths)):
                raise ValueError(f"Invalid historical source paths for {article_id}")
            for source_path in paths:
                path = Path(source_path)
                if (
                    path.is_absolute()
                    or ".." in path.parts
                    or path.as_posix() != source_path
                    or path.suffix.lower() != ".md"
                ):
                    raise ValueError(f"Invalid historical source path: {source_path}")
            sources = sorted(
                {Path(path).parts[0] if len(Path(path).parts) > 1 else "." for path in paths}
            )
            if historical.get("sources") != sources:
                raise ValueError(f"Invalid historical sources for {article_id}")
            dates = historical["dates"]
            if set(dates) != {"published", "updated", "editorial"}:
                raise ValueError(f"Invalid historical dates for {article_id}")
            date_keys = {"original", "normalized", "precision", "timezone", "provenance"}
            for field in ("published", "updated"):
                value = dates[field]
                if value is not None and (
                    not isinstance(value, dict)
                    or set(value) != date_keys
                    or any(not isinstance(value[key], str) for key in ("original", "precision", "provenance"))
                    or any(value[key] is not None and not isinstance(value[key], str) for key in ("normalized", "timezone"))
                ):
                    raise ValueError(f"Invalid historical dates for {article_id}")
            editorial = dates["editorial"]
            if editorial is not None:
                if (
                    not isinstance(editorial, dict)
                    or editorial.get("basis") not in ("published", "updated")
                    or not dates[editorial["basis"]]
                    or not dates[editorial["basis"]]["normalized"]
                    or editorial != {**dates[editorial["basis"]], "basis": editorial["basis"]}
                ):
                    raise ValueError(f"Invalid historical editorial date for {article_id}")
            historical_articles[article_id] = historical

    files = sorted(
        (
            path
            for path in data_dir.rglob("*")
            if path.is_file() and not path.is_symlink() and path.suffix.lower() == ".md"
        ),
        key=lambda path: path.relative_to(data_dir).as_posix(),
    )
    grouped: dict[str, dict[str, Any]] = {}

    for path in files:
        content = path.read_bytes()
        digest = _sha256(content)
        if digest in grouped:
            representative = data_dir / grouped[digest]["source_paths"][0]
            if representative.read_bytes() != content:
                raise ValueError(f"SHA-256 collision detected for {path}")
            entry = grouped[digest]
        else:
            entry = {
                "id": f"sha256:{digest}",
                "sha256": digest,
                "sources": set(),
                "source_paths": [],
                "dates": extract_editorial_dates(content.decode("utf-8")),
            }
            grouped[digest] = entry

        relative_path = path.relative_to(data_dir).as_posix()
        parts = Path(relative_path).parts
        entry["sources"].add(parts[0] if len(parts) > 1 else ".")
        entry["source_paths"].append(relative_path)

    articles = []
    for entry in grouped.values():
        articles.append(
            {
                "id": entry["id"],
                "sha256": entry["sha256"],
                "sources": sorted(entry["sources"]),
                "source_paths": sorted(entry["source_paths"]),
                "dates": entry["dates"],
            }
        )
    articles.sort(key=lambda article: article["id"])

    articles_by_id = {article["id"]: article for article in articles}
    missing_historical = []
    for article_id, historical in historical_articles.items():
        if article_id in articles_by_id:
            if articles_by_id[article_id] != historical:
                raise ValueError(f"Historical metadata differs for {article_id}")
        else:
            for source_path in historical["source_paths"]:
                path = Path(source_path)
                if (data_dir / path).exists() or any(
                    (data_dir / Path(*path.parts[:index])).is_symlink()
                    for index in range(1, len(path.parts) + 1)
                ):
                    raise ValueError(f"Historical source path has changed: {source_path}")
            missing_historical.append(historical)

    unknown_exclusions = (
        set(exclusion_reasons) - set(articles_by_id) - set(historical_articles)
    )
    if unknown_exclusions:
        raise ValueError(f"Excluded articles not found: {sorted(unknown_exclusions)}")

    def snapshot_id(entries: list[dict[str, Any]]) -> str:
        content = json.dumps(
            entries, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return f"sha256:{_sha256(content)}"

    original_snapshot_id = snapshot_id(
        sorted(articles + missing_historical, key=lambda article: article["id"])
    )
    excluded_articles = [
        {**article, "reason": exclusion_reasons[article["id"]]}
        for article in articles
        if article["id"] in exclusion_reasons
    ]
    excluded_articles.extend(
        {**article, "reason": exclusion_reasons[article["id"]], "source_missing": True}
        for article in missing_historical
    )
    excluded_articles.sort(key=lambda article: article["id"])
    articles = [
        article for article in articles if article["id"] not in exclusion_reasons
    ]
    return {
        "schema_version": 1,
        "snapshot_id": snapshot_id(articles),
        "original_snapshot_id": original_snapshot_id,
        "source_corpus_file_count": len(files),
        "source_file_count": sum(len(article["source_paths"]) for article in articles),
        "article_count": len(articles),
        "articles": articles,
        "excluded_articles": excluded_articles,
    }


def write_manifest(output_path: Path, manifest: dict[str, Any]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    project_root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=project_root / "data")
    parser.add_argument(
        "--output",
        type=Path,
        default=project_root / "evaluation/dataset/corpus-snapshot.json",
    )
    parser.add_argument(
        "--exclusions",
        type=Path,
        help="JSON file of reviewed article IDs and exclusion reasons",
    )
    args = parser.parse_args()

    exclusions_path = args.exclusions
    if exclusions_path is None and args.data_dir.resolve() == (project_root / "data").resolve():
        exclusions_path = project_root / "evaluation/dataset/exclusions.json"
    exclusions = (
        json.loads(exclusions_path.read_text(encoding="utf-8"))
        if exclusions_path is not None
        else None
    )
    if exclusions is not None and (
        not isinstance(exclusions, list)
        or not all(isinstance(item, dict) for item in exclusions)
    ):
        raise ValueError("Exclusions must be a list of objects")
    manifest = build_manifest(args.data_dir, exclusions)
    write_manifest(args.output, manifest)
    print(
        f"Wrote {manifest['article_count']} articles from "
        f"{manifest['source_file_count']} Markdown files to {args.output} "
        f"({manifest['snapshot_id']})"
    )


if __name__ == "__main__":
    main()
