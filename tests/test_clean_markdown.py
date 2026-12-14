"""Unit tests for RAG Markdown cleaning and live-blog entry splitting."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pipeline.processing.clean_markdown import (
    _split_frontmatter,
    clean_article_file,
    clean_markdown_body,
    is_cleaned_output_present,
    run_cleaning,
)


def _words(prefix: str, count: int = 30) -> str:
    return " ".join(f"{prefix}{i}" for i in range(count))


class CleanMarkdownTests(unittest.TestCase):
    def test_cargar_mas_kept_inline_in_live_blog_and_stripped_at_footer(self) -> None:
        live_body = (
            "# Elecciones, en directo\n\n"
            "12:3330/11/2026\n\n"
            "Primera noticia\n"
            "---------------\n\n"
            + _words("uno", 30)
            + "\n\nCargar más\n\n"
            "12:2230/11/2026\n\n"
            "Segunda noticia\n"
            "---------------\n\n"
            + _words("dos", 30)
            + "\n"
        )
        cleaned = clean_markdown_body(live_body, media="20minutos", title="Elecciones, en directo")
        self.assertIn("Primera noticia", cleaned)
        self.assertIn("Segunda noticia", cleaned)
        self.assertNotIn("Cargar más", cleaned)

        eitb_footer = (
            "# Titular EITB\n\n"
            + _words("noticia", 35)
            + "\n\nCargar más\n\n[Home](https://orain.eus/es/)\n\nPublicidad\n"
        )
        cleaned_eitb = clean_markdown_body(eitb_footer, media="eitb", title="Titular EITB")
        self.assertIn("noticia0", cleaned_eitb)
        self.assertNotIn("Home", cleaned_eitb)
        self.assertNotIn("Publicidad", cleaned_eitb)

    def test_split_heading_live_blog_into_individual_articles_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "raw"
            cleaned_dir = root / "cleaned"
            src = raw_dir / "elmundo" / "2026-11-30" / "elecciones-directo_abc123.md"
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_text(
                "---\n"
                "article_id: abc123\n"
                "media: elmundo\n"
                "topic: politica_nacional\n"
                "section: Elecciones\n"
                "title: 'Elecciones generales, en directo'\n"
                "url: https://www.elmundo.es/elecciones/directo.html\n"
                "published_at: '2026-11-30T08:00:00Z'\n"
                "language: es\n"
                "tags:\n- Elecciones\n"
                "---\n\n"
                "# Elecciones generales, en directo\n\n"
                + _words("intro", 32)
                + "\n\n13.15\n\n"
                "Albiol valora el resultado en Cataluña\n"
                "---------------------------------------\n\n"
                + _words("albiol", 32)
                + "\n\n13.06\n\n"
                "Illa agradece a Sánchez su servicio\n"
                "-----------------------------------\n\n"
                + _words("illa", 32)
                + "\n\n12.58\n\n"
                "Abascal fija condiciones para pactar\n"
                "------------------------------------\n\n"
                + _words("abascal", 32)
                + "\n",
                encoding="utf-8",
            )

            summary = run_cleaning(input_dir=raw_dir, output_dir=cleaned_dir, min_words=25)
            self.assertEqual(summary["processed"], 1)
            self.assertEqual(summary["split_live_blogs"], 1)
            self.assertEqual(summary["split_entries_created"], 3)
            self.assertEqual(summary["written_files"], 4)

            rel = Path("elmundo/2026-11-30/elecciones-directo_abc123.md")
            self.assertTrue(is_cleaned_output_present(cleaned_dir, rel))

            split_files = sorted((cleaned_dir / "elmundo" / "2026-11-30").glob("*__*.md"))
            self.assertEqual(len(split_files), 3)

            metas = [_split_frontmatter(p.read_text(encoding="utf-8"))[0] for p in split_files]
            titles = {m["title"] for m in metas}
            self.assertEqual(
                titles,
                {
                    "Albiol valora el resultado en Cataluña",
                    "Illa agradece a Sánchez su servicio",
                    "Abascal fija condiciones para pactar",
                },
            )
            self.assertTrue(all("#entry-" in m["url"] for m in metas))
            self.assertEqual(len({m["article_id"] for m in metas}), 3)
            self.assertTrue(any(m["published_at"].startswith("2026-11-30T13:15:00") for m in metas))

            # Incremental run skips already-cleaned split files
            second = run_cleaning(input_dir=raw_dir, output_dir=cleaned_dir, min_words=25)
            self.assertEqual(second["processed"], 0)
            self.assertEqual(second["skipped_existing"], 1)

    def test_split_elpais_footer_timestamped_live_blog(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "elpais.md"
            dst = root / "cleaned" / "elpais.md"
            src.write_text(
                "---\n"
                "article_id: ep01\n"
                "media: elpais\n"
                "topic: politica_nacional\n"
                "title: 'Resultados 29N, en directo'\n"
                "url: https://elpais.com/espana/directo.html\n"
                "published_at: '2026-11-30T07:00:00+01:00'\n"
                "---\n\n"
                "# Resultados 29N, en directo\n\n"
                + _words("resumen", 35)
                + "\n\nLaura Llach\n\n"
                "Abascal exige prioridad nacional\n\n"
                + _words("vox", 35)
                + "\n\nPublicado a las: 13:26 CET 30/11/2026\n\n"
                "Sonia Vizoso\n\n"
                "Besteiro reivindica el legado de Sánchez\n\n"
                + _words("psdeg", 35)
                + "\n\nPublicado a las: 13:09 CET 30/11/2026\n\n"
                "Ivanna Vallespín\n\n"
                "Junts confía en el retorno de Puigdemont\n\n"
                + _words("junts", 35)
                + "\n\nPublicado a las: 13:00 CET 30/11/2026\n",
                encoding="utf-8",
            )
            res = clean_article_file(src, dst, min_words=25)
            self.assertEqual(res["split_entries"], 3)
            self.assertEqual(len(res["output_paths"]), 4)
            first_entry_meta, _ = _split_frontmatter(
                Path(res["output_paths"][1]).read_text(encoding="utf-8")
            )
            self.assertEqual(first_entry_meta["author"], ["Laura Llach"])
            self.assertEqual(first_entry_meta["published_at"], "2026-11-30T13:26:00+01:00")

    def test_analytical_directo_with_few_subheadings_is_not_split(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "elcorreo.md"
            dst = root / "cleaned" / "elcorreo.md"
            src.write_text(
                "---\n"
                "article_id: ec01\n"
                "media: elcorreo\n"
                "topic: politica_nacional\n"
                "title: 'Batalla por el último escaño'\n"
                "url: https://www.elcorreo.com/elecciones/lucha-escano-directo.html\n"
                "published_at: '2026-11-29T20:16:00+01:00'\n"
                "---\n\n"
                "# Batalla por el último escaño\n\n"
                "## Reparto por provincias\n\n"
                + _words("prov", 35)
                + "\n\n### Mayorías posibles\n\n"
                + _words("mayoria", 35)
                + "\n\n### Evolución del escrutinio\n\n"
                + _words("evolucion", 35)
                + "\n",
                encoding="utf-8",
            )
            res = clean_article_file(src, dst, min_words=25)
            self.assertEqual(res["split_entries"], 0)
            self.assertEqual(len(res["output_paths"]), 1)


if __name__ == "__main__":
    unittest.main()
