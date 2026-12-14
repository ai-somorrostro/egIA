import unittest
from datetime import datetime, timezone

from storage.elastic.gpu_metrics import ElasticsearchHTTP, parse_nvidia_smi_output


SAMPLE = (
    "0, NVIDIA A800 40GB Active, GPU-1234, 45, 10, 40960, 1024, 39936, "
    "34, 120.5, 400, N/A, 1410, 1000\n"
)


class ParseNvidiaSmiOutputTests(unittest.TestCase):
    def test_parses_gpu_metrics_and_unavailable_values(self):
        collected_at = datetime(2026, 12, 14, tzinfo=timezone.utc)
        documents = parse_nvidia_smi_output(
            SAMPLE, host_name="g1-gpu", collected_at=collected_at
        )

        self.assertEqual(len(documents), 1)
        document = documents[0]
        self.assertEqual(document["@timestamp"], "2026-12-14T00:00:00.000+00:00")
        self.assertEqual(document["host"]["name"], "g1-gpu")
        self.assertEqual(document["gpu"]["name"], "NVIDIA A800 40GB Active")
        self.assertEqual(document["gpu"]["utilization_percent"], 45.0)
        self.assertEqual(document["gpu"]["memory_used_mib"], 1024.0)
        self.assertIsNone(document["gpu"]["fan_speed_percent"])

    def test_rejects_malformed_rows(self):
        with self.assertRaisesRegex(ValueError, "Expected 14"):
            parse_nvidia_smi_output("0, incomplete")

    def test_rejects_empty_output(self):
        with self.assertRaisesRegex(RuntimeError, "no GPU metrics"):
            parse_nvidia_smi_output("\n")


class ElasticsearchHostTests(unittest.TestCase):
    def test_normalizes_host_and_preserves_explicit_port(self):
        self.assertEqual(
            ElasticsearchHTTP._normalize_host("es.example", "https", "9200"),
            "https://es.example:9200",
        )
        self.assertEqual(
            ElasticsearchHTTP._normalize_host("https://es.example:9443", "https", "9200"),
            "https://es.example:9443",
        )


if __name__ == "__main__":
    unittest.main()
