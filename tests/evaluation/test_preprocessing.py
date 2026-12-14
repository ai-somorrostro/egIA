import unittest

from evaluation.dataset.preprocessing import (
    TokenizerBudget,
    aggregate_chunk_scores,
    chunk_article,
    clean_markdown,
)


class MarkdownCleaningTests(unittest.TestCase):
    def test_keeps_article_text_and_removes_markdown_and_player_markup(self) -> None:
        cleaned = clean_markdown(
            "---\ntitle: \"Headline\"\ncreated: 2026-11-26\n---\n"
            "## Main story with [linked facts](https://example.test)\n\n"
            "![Caption with details](https://example.test/image.jpg)\n\n"
            "<video controls><source src=\"https://example.test/video\">"
            "<p>Enable JavaScript</p></video>\n\nPublicidad"
        )

        self.assertIn("Headline", cleaned)
        self.assertIn("Main story with linked facts", cleaned)
        self.assertIn("Caption with details", cleaned)
        self.assertNotIn("https://", cleaned)
        self.assertNotIn("Enable JavaScript", cleaned)
        self.assertNotIn("Publicidad", cleaned)


class ChunkingTests(unittest.TestCase):
    def test_chunks_fit_every_tokenizer_and_preserve_words_and_traceability(self) -> None:
        tokenizers = [
            TokenizerBudget("word-count", lambda text: len(text.split()), "doc: "),
            TokenizerBudget("character-budget", lambda text: len(text), "D:"),
        ]
        text = "First sentence. Second sentence with more words."
        chunks = chunk_article("article-1", text, tokenizers, max_tokens=24)

        self.assertGreater(len(chunks), 1)
        self.assertEqual(
            " ".join(chunk["text"] for chunk in chunks), text
        )
        for index, chunk in enumerate(chunks):
            self.assertEqual(chunk["article_id"], "article-1")
            self.assertEqual(chunk["index"], index)
            self.assertEqual(
                chunk["token_counts"],
                {
                    "character-budget": len("D:" + chunk["text"]),
                    "word-count": len(("doc: " + chunk["text"]).split()),
                },
            )
            self.assertLessEqual(max(chunk["token_counts"].values()), 24)

    def test_oversized_single_word_is_reported(self) -> None:
        with self.assertRaisesRegex(ValueError, "single word"):
            chunk_article(
                "article-1",
                "unbreakable",
                [TokenizerBudget("characters", len)],
                max_tokens=4,
            )

    def test_aggregation_uses_maximum_and_returns_one_score_per_article(self) -> None:
        chunks = [
            {"chunk_id": "a-1", "article_id": "article-a"},
            {"chunk_id": "a-2", "article_id": "article-a"},
            {"chunk_id": "b-1", "article_id": "article-b"},
        ]

        self.assertEqual(
            aggregate_chunk_scores(chunks, {"a-1": 0.3, "a-2": 0.8, "b-1": 0.4}),
            {"article-a": 0.8, "article-b": 0.4},
        )

    def test_aggregation_rejects_missing_chunk_scores(self) -> None:
        with self.assertRaisesRegex(ValueError, "Missing score"):
            aggregate_chunk_scores(
                [{"chunk_id": "a-1", "article_id": "article-a"}], {}
            )


if __name__ == "__main__":
    unittest.main()
