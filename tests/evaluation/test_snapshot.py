import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from evaluation.dataset.snapshot import build_manifest, write_manifest


class SnapshotManifestTests(unittest.TestCase):
    def test_manifest_is_reproducible_and_consolidates_exact_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            data_dir = root / "data"
            first = data_dir / "source-a" / "first.md"
            duplicate = data_dir / "source-b" / "duplicate.md"
            unique = data_dir / "source-b" / "unique.md"
            first.parent.mkdir(parents=True)
            duplicate.parent.mkdir(parents=True)

            first_content = b"same article\n"
            unique_content = b"different article\n"
            first.write_bytes(first_content)
            duplicate.write_bytes(first_content)
            unique.write_bytes(unique_content)
            original_bytes = {
                path: path.read_bytes() for path in (first, duplicate, unique)
            }

            manifest = build_manifest(data_dir)
            repeated_manifest = build_manifest(data_dir)
            output_path = root / "snapshot.json"
            write_manifest(output_path, manifest)

            self.assertEqual(manifest, repeated_manifest)
            self.assertEqual(manifest["source_file_count"], 3)
            self.assertEqual(manifest["article_count"], 2)

            duplicate_article = next(
                article
                for article in manifest["articles"]
                if article["sha256"] == hashlib.sha256(first_content).hexdigest()
            )
            self.assertEqual(
                duplicate_article["source_paths"],
                ["source-a/first.md", "source-b/duplicate.md"],
            )
            self.assertEqual(duplicate_article["sources"], ["source-a", "source-b"])
            self.assertEqual(
                duplicate_article["id"],
                f"sha256:{hashlib.sha256(first_content).hexdigest()}",
            )
            self.assertEqual(
                json.loads(output_path.read_text(encoding="utf-8")), manifest
            )
            self.assertEqual(
                {path: path.read_bytes() for path in original_bytes},
                original_bytes,
            )

    def test_explicit_exclusion_preserves_original_snapshot_and_sources(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_dir = Path(temporary_directory)
            video = data_dir / "video.md"
            article = data_dir / "article.md"
            video.write_text("video only", encoding="utf-8")
            article.write_text("article with embedded video", encoding="utf-8")
            article_id = "sha256:" + hashlib.sha256(video.read_bytes()).hexdigest()
            original = build_manifest(data_dir)
            excluded = build_manifest(
                data_dir, [{"article_id": article_id, "reason": "video only"}]
            )

            self.assertEqual(excluded["original_snapshot_id"], original["snapshot_id"])
            self.assertNotEqual(excluded["snapshot_id"], original["snapshot_id"])
            self.assertEqual(excluded["source_corpus_file_count"], 2)
            self.assertEqual(excluded["source_file_count"], 1)
            self.assertEqual(excluded["article_count"], 1)
            self.assertEqual(excluded["articles"][0]["source_paths"], ["article.md"])
            self.assertEqual(excluded["excluded_articles"][0]["source_paths"], ["video.md"])
            self.assertEqual(excluded["excluded_articles"][0]["reason"], "video only")
            self.assertEqual(video.read_text(encoding="utf-8"), "video only")
            self.assertEqual(
                excluded, build_manifest(data_dir, [{"article_id": article_id, "reason": "video only"}])
            )

    def test_invalid_or_stale_exclusions_fail(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_dir = Path(temporary_directory)
            (data_dir / "article.md").write_text("article", encoding="utf-8")
            article_id = "sha256:" + hashlib.sha256(b"article").hexdigest()
            with self.assertRaisesRegex(ValueError, "not found"):
                build_manifest(data_dir, [{"article_id": "sha256:" + "0" * 64, "reason": "video"}])
            with self.assertRaisesRegex(ValueError, "Missing exclusion reason"):
                build_manifest(data_dir, [{"article_id": article_id, "reason": ""}])
            with self.assertRaisesRegex(ValueError, "Duplicate exclusion"):
                build_manifest(data_dir, [
                    {"article_id": article_id, "reason": "video"},
                    {"article_id": article_id, "reason": "video"},
                ])

    def test_removed_excluded_source_uses_explicit_historical_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_dir = Path(temporary_directory)
            video = data_dir / "video.md"
            video.write_text("video only", encoding="utf-8")
            (data_dir / "article.md").write_text("article", encoding="utf-8")
            original = build_manifest(data_dir)
            historical = next(
                item for item in original["articles"] if item["source_paths"] == ["video.md"]
            )
            exclusions = [{
                "article_id": historical["id"],
                "reason": "video only",
                "historical_article": historical,
            }]
            before = build_manifest(data_dir, exclusions)
            video.unlink()
            after = build_manifest(data_dir, exclusions)

            self.assertEqual(after["snapshot_id"], before["snapshot_id"])
            self.assertEqual(after["original_snapshot_id"], original["snapshot_id"])
            self.assertEqual(after["source_corpus_file_count"], 1)
            self.assertTrue(after["excluded_articles"][0]["source_missing"])
            self.assertEqual(after, build_manifest(data_dir, exclusions))

            for invalid in (
                {**historical, "sha256": "wrong"},
                {**historical, "sources": ["wrong"]},
                {**historical, "source_paths": ["../video.md"]},
                {**historical, "dates": {}},
            ):
                with self.subTest(invalid=invalid):
                    with self.assertRaises(ValueError):
                        build_manifest(data_dir, [{**exclusions[0], "historical_article": invalid}])

            video.write_text("different content", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "source path has changed"):
                build_manifest(data_dir, exclusions)
            video.write_text("video only", encoding="utf-8")
            self.assertEqual(build_manifest(data_dir, exclusions), before)


if __name__ == "__main__":
    unittest.main()
