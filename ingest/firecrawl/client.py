"""HTTP client for the local Firecrawl v2 API."""

from __future__ import annotations

import os
import threading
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
        self.max_retries = max_retries
        self._local = threading.local()

    def _get_session(self) -> requests.Session:
        """Return a thread-local ``requests.Session`` with retry configuration."""
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            retry = Retry(
                total=self.max_retries,
                read=self.max_retries,
                connect=self.max_retries,
                backoff_factor=1.0,
                status_forcelist=(429, 500, 502, 503, 504),
                allowed_methods=frozenset({"GET", "POST"}),
                respect_retry_after_header=True,
                raise_on_status=False,
            )
            adapter = HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=8)
            session.mount("http://", adapter)
            session.mount("https://", adapter)
            self._local.session = session
        return session

    def healthcheck(self) -> bool:
        """Return True if the Firecrawl API responds on ``/scrape`` or root."""
        root = self.base_url.removesuffix("/v2")
        try:
            resp = self._get_session().get(root, timeout=5)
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
        headers: dict[str, str] | None = None,
        mobile: bool | None = None,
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
        if headers:
            payload["headers"] = headers
        if mobile is not None:
            payload["mobile"] = mobile

        try:
            resp = self._get_session().post(
                f"{self.base_url}/scrape",
                json=payload,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise FirecrawlError(f"Request error scraping {url}: {exc}") from exc

        try:
            body = resp.json()
        except ValueError as exc:
            raise FirecrawlError(f"Non-JSON response ({resp.status_code}) for {url}") from exc

        if not isinstance(body, dict) or resp.status_code >= 400 or not body.get("success"):
            msg = body.get("error") if isinstance(body, dict) else None
            msg = msg or resp.text[:300]
            raise FirecrawlError(f"Scrape failed ({resp.status_code}) for {url}: {msg}")

        data = body.get("data")
        return data if isinstance(data, dict) else {}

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
        session = self._get_session()
        try:
            resp = session.post(
                f"{self.base_url}/crawl",
                json=payload,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise FirecrawlError(f"Crawl start request error for {url}: {exc}") from exc

        try:
            body = resp.json()
        except ValueError as exc:
            raise FirecrawlError(f"Crawl start non-JSON ({resp.status_code}) for {url}") from exc

        if not isinstance(body, dict) or resp.status_code >= 400 or not body.get("success") or not body.get("id"):
            raise FirecrawlError(f"Crawl start failed ({resp.status_code}) for {url}: {body}")

        crawl_id = body["id"]
        deadline = time.monotonic() + max_wait_seconds
        while time.monotonic() < deadline:
            try:
                poll_resp = session.get(f"{self.base_url}/crawl/{crawl_id}", timeout=self.timeout)
                poll = poll_resp.json()
            except (requests.RequestException, ValueError) as exc:
                raise FirecrawlError(f"Crawl poll failed for {crawl_id}: {exc}") from exc

            if not isinstance(poll, dict) or poll_resp.status_code >= 400:
                raise FirecrawlError(f"Crawl poll error ({poll_resp.status_code}) for {crawl_id}: {poll}")
            status = poll.get("status")
            if status in ("completed", "failed", "cancelled"):
                return poll
            time.sleep(poll_interval)

        raise FirecrawlError(f"Crawl {crawl_id} timed out after {max_wait_seconds}s")
