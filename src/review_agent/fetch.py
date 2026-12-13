"""HTTP page fetching with timeouts, user-agent headers, retries, and graceful failure."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
BLOCKED_STATUS_CODES = frozenset({401, 403, 451})


@dataclass(frozen=True)
class FetchResult:
    """Outcome of fetching a single web page."""

    url: str
    html: str | None = None
    status_code: int | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        """Return True if non-empty HTML was retrieved."""
        return bool(self.html and self.html.strip())


def fetch_page(
    url: str,
    *,
    timeout: float = 12.0,
    max_retries: int = 2,
    backoff_seconds: float = 0.5,
    session: requests.Session | None = None,
) -> FetchResult:
    """Download an HTML page with realistic headers, retries, and graceful errors.

    Args:
        url: Target HTTP or HTTPS URL.
        timeout: Per-request timeout in seconds.
        max_retries: Number of retry attempts for transient failures.
        backoff_seconds: Base delay between retries (doubled each attempt).
        session: Optional requests.Session for connection pooling or testing.

    Returns:
        FetchResult containing HTML on success, or error details on failure.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return FetchResult(url=url, error=f"Invalid URL: {url}")

    headers = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    client = session or requests.Session()
    attempts = max(1, max_retries + 1)

    last_error = "Unknown fetch error"
    last_status: int | None = None

    for attempt in range(1, attempts + 1):
        try:
            response = client.get(url, headers=headers, timeout=timeout, allow_redirects=True)
            last_status = response.status_code
        except requests.RequestException as exc:
            last_error = f"Network error: {exc}"
            logger.warning(
                "Fetch attempt %d/%d failed for %s: %s", attempt, attempts, url, exc
            )
            if attempt < attempts and backoff_seconds > 0:
                time.sleep(backoff_seconds * (2 ** (attempt - 1)))
            continue

        if response.status_code in BLOCKED_STATUS_CODES:
            msg = f"Access blocked or paywalled (HTTP {response.status_code})"
            logger.info("Skipping %s: %s", url, msg)
            return FetchResult(url=url, status_code=response.status_code, error=msg)

        if response.status_code in RETRYABLE_STATUS_CODES:
            last_error = f"Transient HTTP {response.status_code}"
            logger.warning(
                "Fetch attempt %d/%d got HTTP %d for %s",
                attempt,
                attempts,
                response.status_code,
                url,
            )
            if attempt < attempts and backoff_seconds > 0:
                time.sleep(backoff_seconds * (2 ** (attempt - 1)))
            continue

        if response.status_code >= 400:
            msg = f"HTTP {response.status_code}"
            logger.info("Skipping %s: %s", url, msg)
            return FetchResult(url=url, status_code=response.status_code, error=msg)

        content_type = response.headers.get("Content-Type", "").lower()
        if content_type and "html" not in content_type and "xml" not in content_type and "text/plain" not in content_type:
            msg = f"Unsupported content type: {content_type}"
            logger.info("Skipping %s: %s", url, msg)
            return FetchResult(url=url, status_code=response.status_code, error=msg)

        if not response.text or not response.text.strip():
            return FetchResult(
                url=url, status_code=response.status_code, error="Empty response body"
            )

        return FetchResult(url=url, html=response.text, status_code=response.status_code)

    return FetchResult(url=url, status_code=last_status, error=last_error)
