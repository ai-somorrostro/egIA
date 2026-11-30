"""HTTP client for the local Firecrawl v2 API."""

from __future__ import annotations

import os
import time
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class FirecrawlError(RuntimeError):
    """Raised when a Firecrawl API call fails or returns an error payload."""


class FirecrawlClient:
    """Thin, thread-safe client for Firecrawl v2 ``/scrape`` and ``/crawl`` endpoints."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout: int = 90,
        max_retries: int = 3,
    ) -> None:
        port = os.getenv("FIRECRAWL_PORT", "3002")
        resolved = base_url or os.getenv("FIRECRAWL_BASE_URL") or f"http://localhost:{port}/v2"
        self.base_url = resolved.rstrip("/")
        self.timeout = timeout

        self._session = requests.Session()
        retry = Retry(
            total=max_retries,
            backoff_factor=1.0,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET", "POST"}),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=16, pool_maxsize=16)
        self._session.mount("http://", adapter)
        self._session.mount("https://", adapter)

    def healthcheck(self) -> bool:
        """Return True if the Firecrawl API responds on ``/scrape`` or root."""
        root = self.base_url.removesuffix("/v2")
        try:
            resp = self._session.get(root, timeout=5)
            return resp.status_code < 500
        except requests.RequestException:
            return False

    def scrape(
        self,
        url: str,
        *,
        formats: list[str] | None = None,
        only_main_content: bool = True,
        remove_base64_images: bool = True,
        include_tags: list[str] | None = None,
        exclude_tags: list[str] | None = None,
        wait_for: int | None = None,
    ) -> dict[str, Any]:
        """Call ``POST /v2/scrape`` and return the ``data`` dictionary."""
        payload: dict[str, Any] = {
            "url": url,
            "formats": formats or ["markdown"],
            "onlyMainContent": only_main_content,
            "removeBase64Images": remove_base64_images,
        }
        if include_tags:
            payload["includeTags"] = include_tags
        if exclude_tags:
            payload["excludeTags"] = exclude_tags
        if wait_for is not None:
            payload["waitFor"] = wait_for

        resp = self._session.post(
            f"{self.base_url}/scrape",
            json=payload,
            timeout=self.timeout,
        )
        try:
            body = resp.json()
        except ValueError as exc:
            raise FirecrawlError(f"Non-JSON response ({resp.status_code}) for {url}") from exc

        if resp.status_code >= 400 or not body.get("success"):
            msg = body.get("error") or resp.text[:300]
            raise FirecrawlError(f"Scrape failed ({resp.status_code}) for {url}: {msg}")

        return body.get("data", {})

    def crawl(
        self,
        url: str,
        *,
        limit: int = 20,
        max_discovery_depth: int = 1,
        ignore_robots_txt: bool = True,
        sitemap: str = "skip",
        formats: list[str] | None = None,
        only_main_content: bool = True,
        include_tags: list[str] | None = None,
        exclude_tags: list[str] | None = None,
        poll_interval: float = 2.0,
        max_wait_seconds: int = 180,
    ) -> dict[str, Any]:
        """Start a ``POST /v2/crawl`` job and poll until completion."""
        scrape_options: dict[str, Any] = {
            "formats": formats or ["markdown", "links"],
            "onlyMainContent": only_main_content,
        }
        if include_tags:
            scrape_options["includeTags"] = include_tags
        if exclude_tags:
            scrape_options["excludeTags"] = exclude_tags
        payload: dict[str, Any] = {
            "url": url,
            "limit": limit,
            "maxDiscoveryDepth": max_discovery_depth,
            "ignoreRobotsTxt": ignore_robots_txt,
            "sitemap": sitemap,
            "scrapeOptions": scrape_options,
        }
        resp = self._session.post(
            f"{self.base_url}/crawl",
            json=payload,
            timeout=self.timeout,
        )
        body = resp.json()
        if resp.status_code >= 400 or not body.get("success"):
            raise FirecrawlError(f"Crawl start failed ({resp.status_code}) for {url}: {body}")

        crawl_id = body["id"]
        deadline = time.monotonic() + max_wait_seconds
        while time.monotonic() < deadline:
            poll = self._session.get(f"{self.base_url}/crawl/{crawl_id}", timeout=self.timeout).json()
            status = poll.get("status")
            if status in ("completed", "failed", "cancelled"):
                return poll
            time.sleep(poll_interval)

        raise FirecrawlError(f"Crawl {crawl_id} timed out after {max_wait_seconds}s")
