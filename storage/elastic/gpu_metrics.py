"""Collect NVIDIA GPU metrics and index them in Elasticsearch."""

from __future__ import annotations

import argparse
import csv
import io
import logging
import math
import os
import socket
import subprocess
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

import requests
from requests.adapters import HTTPAdapter
import urllib3

INDEX_NAME = os.getenv("GPU_METRICS_INDEX", "egia-gpu-metrics")
POLL_INTERVAL_SECONDS = 60
NVIDIA_SMI_QUERY = (
    "index,name,uuid,utilization.gpu,utilization.memory,memory.total,memory.used,"
    "memory.free,temperature.gpu,power.draw,power.limit,fan.speed,"
    "clocks.current.graphics,clocks.current.memory"
)
logger = logging.getLogger("egia.gpu_metrics")

INDEX_BODY: dict[str, Any] = {
    "settings": {"number_of_shards": 1, "number_of_replicas": 1},
    "mappings": {
        "dynamic": "strict",
        "properties": {
            "@timestamp": {"type": "date"},
            "host": {"properties": {"name": {"type": "keyword"}}},
            "gpu": {
                "properties": {
                    "index": {"type": "integer"},
                    "name": {"type": "keyword"},
                    "uuid": {"type": "keyword"},
                    "utilization_percent": {"type": "float"},
                    "memory_utilization_percent": {"type": "float"},
                    "memory_total_mib": {"type": "long"},
                    "memory_used_mib": {"type": "long"},
                    "memory_free_mib": {"type": "long"},
                    "temperature_celsius": {"type": "float"},
                    "power_draw_watts": {"type": "float"},
                    "power_limit_watts": {"type": "float"},
                    "fan_speed_percent": {"type": "float"},
                    "graphics_clock_mhz": {"type": "integer"},
                    "memory_clock_mhz": {"type": "integer"},
                }
            },
        },
    },
}


def _numeric(value: str) -> float | None:
    normalized = value.strip().strip("%").strip()
    if normalized.lower() in {"", "n/a", "[n/a]", "not supported", "[not supported]"}:
        return None
    result = float(normalized)
    if not math.isfinite(result):
        raise ValueError(f"Invalid non-finite nvidia-smi value: {value!r}")
    return result


def parse_nvidia_smi_output(
    output: str,
    *,
    host_name: str | None = None,
    collected_at: datetime | None = None,
) -> list[dict[str, Any]]:
    """Convert nvidia-smi CSV rows to Elasticsearch documents."""
    timestamp = collected_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    timestamp_text = timestamp.astimezone(timezone.utc).isoformat(timespec="milliseconds")
    host = host_name or socket.gethostname()
    documents: list[dict[str, Any]] = []

    for line_number, row in enumerate(csv.reader(io.StringIO(output), skipinitialspace=True), 1):
        values = [value.strip() for value in row]
        if not values or all(not value for value in values):
            continue
        if len(values) != 14:
            raise ValueError(
                f"Expected 14 nvidia-smi columns on line {line_number}, got {len(values)}"
            )
        index_value = _numeric(values[0])
        if index_value is None or not index_value.is_integer():
            raise ValueError(f"Invalid GPU index on line {line_number}: {values[0]!r}")
        numbers = [_numeric(value) for value in values[3:]]
        documents.append(
            {
                "@timestamp": timestamp_text,
                "host": {"name": host},
                "gpu": {
                    "index": int(index_value),
                    "name": values[1],
                    "uuid": values[2],
                    "utilization_percent": numbers[0],
                    "memory_utilization_percent": numbers[1],
                    "memory_total_mib": numbers[2],
                    "memory_used_mib": numbers[3],
                    "memory_free_mib": numbers[4],
                    "temperature_celsius": numbers[5],
                    "power_draw_watts": numbers[6],
                    "power_limit_watts": numbers[7],
                    "fan_speed_percent": numbers[8],
                    "graphics_clock_mhz": numbers[9],
                    "memory_clock_mhz": numbers[10],
                },
            }
        )

    if not documents:
        raise RuntimeError("nvidia-smi returned no GPU metrics")
    return documents


class FingerprintAdapter(HTTPAdapter):
    """Pin the Elasticsearch HTTPS certificate when configured by fingerprint."""

    def __init__(self, fingerprint: str) -> None:
        self.fingerprint = fingerprint.replace(":", "").strip()
        super().__init__()

    def init_poolmanager(self, connections: int, maxsize: int, block: bool = False, **kwargs: Any) -> None:
        kwargs["assert_fingerprint"] = self.fingerprint
        self.poolmanager = urllib3.PoolManager(
            num_pools=connections, maxsize=maxsize, block=block, **kwargs
        )


class ElasticsearchHTTP:
    """Small requests-based client using the repository's ES_* environment settings."""

    def __init__(self) -> None:
        scheme = (os.getenv("ES_SCHEME") or "https").strip()
        port = (os.getenv("ES_HTTP_PORT") or "9200").strip()
        raw_hosts = os.getenv("ES_HOSTS")
        if raw_hosts:
            hosts = [part.strip() for part in raw_hosts.split(",") if part.strip()]
        else:
            hosts = [
                value.strip()
                for name in ("ES_NODE_1_HOST", "ES_NODE_2_HOST", "ES_NODE_3_HOST")
                if (value := os.getenv(name)) and value.strip()
            ]
        if not hosts:
            raise RuntimeError("Set ES_HOSTS or at least one ES_NODE_1_HOST/ES_NODE_2_HOST/ES_NODE_3_HOST")

        self.hosts = [self._normalize_host(host, scheme, port) for host in hosts]
        self.timeout = float(os.getenv("ES_REQUEST_TIMEOUT_SECONDS", "15"))
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})

        api_key = os.getenv("ES_API_KEY")
        username = os.getenv("ES_USERNAME")
        password = os.getenv("ES_PASSWORD")
        if api_key:
            self.session.headers["Authorization"] = f"ApiKey {api_key}"
        elif username and password:
            self.session.auth = (username, password)
        elif username or password:
            raise RuntimeError("Set both ES_USERNAME and ES_PASSWORD, or configure ES_API_KEY")

        fingerprint = os.getenv("ES_SSL_ASSERT_FINGERPRINT")
        ca_cert = os.getenv("ES_CA_CERT_PATH")
        verify_value = (os.getenv("ES_VERIFY_TLS") or "true").strip().lower()
        verify_tls = verify_value not in {"0", "false", "no", "off"}
        if fingerprint:
            self.session.mount("https://", FingerprintAdapter(fingerprint))
            self.verify: bool | str = False
        elif ca_cert and verify_tls:
            self.verify = ca_cert
        else:
            self.verify = verify_tls

    @staticmethod
    def _normalize_host(host: str, scheme: str, port: str) -> str:
        candidate = host if "://" in host else f"{scheme}://{host}"
        parsed = urlsplit(candidate)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError(f"Invalid Elasticsearch host: {host!r}")
        if parsed.username or parsed.password or parsed.path not in {"", "/"}:
            raise ValueError("ES hosts must contain only a hostname and optional port")
        netloc = parsed.netloc if parsed.port else f"{parsed.hostname}:{port}"
        return urlunsplit((parsed.scheme, netloc, "", "", ""))

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        expected_status: tuple[int, ...] = (),
    ) -> requests.Response:
        failures: list[str] = []
        for host in self.hosts:
            try:
                response = self.session.request(
                    method,
                    f"{host}{path}",
                    json=json_body,
                    timeout=self.timeout,
                    verify=self.verify,
                )
            except requests.RequestException as exc:
                failures.append(f"{host}: {type(exc).__name__}: {exc}")
                continue
            if response.status_code in expected_status or response.ok:
                return response
            if response.status_code < 500:
                raise RuntimeError(
                    f"Elasticsearch returned HTTP {response.status_code} for {method} {path}"
                )
            failures.append(f"{host}: HTTP {response.status_code}")
        raise RuntimeError("Elasticsearch request failed: " + "; ".join(failures))

    def ensure_index(self) -> None:
        index_path = "/" + quote(INDEX_NAME, safe="")
        response = self.request("HEAD", index_path, expected_status=(404,))
        if response.status_code == 404:
            self.request("PUT", index_path, json_body=INDEX_BODY)
            logger.info("Created Elasticsearch index %s", INDEX_NAME)

    def index_documents(self, documents: list[dict[str, Any]]) -> None:
        index_path = "/" + quote(INDEX_NAME, safe="") + "/_doc/"
        for document in documents:
            gpu = document["gpu"]
            document_id = quote(f"{gpu['uuid']}:{document['@timestamp']}", safe="")
            self.request("PUT", index_path + document_id, json_body=document)


def collect_metrics() -> list[dict[str, Any]]:
    result = subprocess.run(
        [
            "nvidia-smi",
            f"--query-gpu={NVIDIA_SMI_QUERY}",
            "--format=csv,noheader,nounits",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    return parse_nvidia_smi_output(result.stdout)


def run_once(client: ElasticsearchHTTP) -> None:
    documents = collect_metrics()
    client.ensure_index()
    client.index_documents(documents)
    logger.info("Indexed %d GPU metric document(s) in %s", len(documents), INDEX_NAME)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--once", action="store_true", help="collect and index one sample, then exit"
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        client = ElasticsearchHTTP()
    except (RuntimeError, ValueError) as exc:
        logger.error("Invalid Elasticsearch configuration: %s", exc)
        return 2

    if args.once:
        try:
            run_once(client)
        except Exception:
            logger.exception("GPU metrics collection failed")
            return 1
        return 0

    while True:
        started = time.monotonic()
        try:
            run_once(client)
        except Exception:
            logger.exception("GPU metrics collection failed; retrying next minute")
        time.sleep(max(0.0, POLL_INTERVAL_SECONDS - (time.monotonic() - started)))


if __name__ == "__main__":
    raise SystemExit(main())
