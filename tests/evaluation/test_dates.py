import unittest

from evaluation.dataset.dates import extract_editorial_dates


class EditorialDateTests(unittest.TestCase):
    def test_prefers_updated_date_and_ignores_capture_date(self) -> None:
        dates = extract_editorial_dates(
            "---\n"
            "published: 2026-11-24\n"
            "updated: 25/11/2026 - 11:01\n"
            "created: 2026-11-30\n"
            "---\n"
        )

        self.assertEqual(dates["published"]["normalized"], "2026-11-24")
        self.assertEqual(
            dates["updated"]["normalized"], "2026-11-25T11:01"
        )
        self.assertEqual(dates["updated"]["precision"], "minute")
        self.assertEqual(dates["updated"]["provenance"], "front_matter:updated")
        self.assertEqual(dates["editorial"]["basis"], "updated")

    def test_extracts_publication_and_update_from_g24_byline(self) -> None:
        dates = extract_editorial_dates(
            "---\npublished:\ncreated: 2026-11-26\n---\n"
            "G24.gal 26/11/2026 08:01 Última actualización 26/11/2026 11:24\n"
        )

        self.assertEqual(
            dates["published"]["normalized"], "2026-11-26T08:01"
        )
        self.assertEqual(dates["published"]["provenance"], "body:g24_byline")
        self.assertEqual(
            dates["updated"]["normalized"], "2026-11-26T11:24"
        )
        self.assertEqual(dates["updated"]["provenance"], "body:ultima_actualizacion")

    def test_extracts_g24_publication_when_update_is_not_listed(self) -> None:
        dates = extract_editorial_dates(
            "---\npublished:\ncreated: 2026-11-26\n---\n"
            "G24.gal 03/11/2026 23:11\n"
        )

        self.assertEqual(
            dates["published"]["normalized"], "2026-11-03T23:11"
        )
        self.assertEqual(dates["published"]["provenance"], "body:g24_byline")

    def test_preserves_ambiguous_values_and_does_not_infer_missing_dates(self) -> None:
        dates = extract_editorial_dates(
            "---\npublished: 31/02/2026\ncreated: 2026-11-26\n---\n"
        )

        self.assertEqual(dates["published"]["original"], "31/02/2026")
        self.assertIsNone(dates["published"]["normalized"])
        self.assertIsNone(dates["updated"])
        self.assertIsNone(dates["editorial"])

        missing_dates = extract_editorial_dates(
            "---\ncreated: 2026-11-26\n---\n"
        )
        self.assertIsNone(missing_dates["published"])
        self.assertIsNone(missing_dates["updated"])
        self.assertIsNone(missing_dates["editorial"])

    def test_time_only_update_does_not_override_known_publication_date(self) -> None:
        dates = extract_editorial_dates(
            "---\npublished: 2026-11-24\n---\nActualizado a las 21:42\n"
        )

        self.assertEqual(dates["updated"]["original"], "21:42")
        self.assertEqual(dates["updated"]["precision"], "time")
        self.assertIsNone(dates["updated"]["normalized"])
        self.assertEqual(dates["editorial"]["basis"], "published")

    def test_preserves_explicit_timezone_and_timestamp_precision(self) -> None:
        dates = extract_editorial_dates(
            "---\npublished: 2026-11-25T11:01:00+01:00\n---\n"
        )

        self.assertEqual(
            dates["published"]["normalized"], "2026-11-25T11:01:00+01:00"
        )
        self.assertEqual(dates["published"]["precision"], "second")
        self.assertEqual(dates["published"]["timezone"], "+01:00")


if __name__ == "__main__":
    unittest.main()
