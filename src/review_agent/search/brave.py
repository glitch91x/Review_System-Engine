"""Brave Search API provider implementation."""

from __future__ import annotations

import logging
from typing import Any

import requests

from review_agent.schemas import SearchResult
from review_agent.search.base import SearchError, SearchProvider

logger = logging.getLogger(__name__)

BRAVE_SEARCH_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"


class BraveSearchProvider(SearchProvider):
    """SearchProvider backed by the Brave Web Search API."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout: float = 15.0,
        session: requests.Session | None = None,
    ) -> None:
        """Initialize the Brave Search provider.

        Args:
            api_key: Brave Search API subscription token.
            timeout: HTTP request timeout in seconds.
            session: Optional requests.Session for connection reuse or testing.
        """
        if not api_key or not api_key.strip():
            raise SearchError(
                "Missing BRAVE_API_KEY. Set BRAVE_API_KEY in your .env file or environment."
            )
        self._api_key = api_key.strip()
        self._timeout = timeout
        self._session = session or requests.Session()

    @property
    def name(self) -> str:
        """Return the provider identifier."""
        return "brave"

    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        """Query the Brave Web Search API and normalize results."""
        cleaned_query = query.strip()
        if not cleaned_query:
            return []

        count = max(1, min(max_results, 20))
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "X-Subscription-Token": self._api_key,
        }
        params: dict[str, str | int] = {"q": cleaned_query, "count": count}

        logger.info("Searching Brave for %r (count=%d)", cleaned_query, count)
        try:
            response = self._session.get(
                BRAVE_SEARCH_ENDPOINT,
                headers=headers,
                params=params,
                timeout=self._timeout,
            )
        except requests.RequestException as exc:
            raise SearchError(f"Brave Search request failed: {exc}") from exc

        if response.status_code in (401, 403):
            raise SearchError(
                "Brave Search API rejected the request (invalid or unauthorized BRAVE_API_KEY)."
            )
        if response.status_code == 429:
            raise SearchError("Brave Search API rate limit exceeded. Please retry later.")
        if response.status_code >= 400:
            raise SearchError(
                f"Brave Search API returned HTTP {response.status_code}: {response.text[:200]}"
            )

        try:
            payload: dict[str, Any] = response.json()
        except ValueError as exc:
            raise SearchError("Brave Search API returned invalid JSON.") from exc

        raw_results = payload.get("web", {}).get("results", [])
        if not isinstance(raw_results, list):
            logger.warning("Unexpected Brave Search payload structure: %r", type(raw_results))
            return []

        results: list[SearchResult] = []
        for idx, item in enumerate(raw_results, start=1):
            if not isinstance(item, dict):
                continue
            url = str(item.get("url", "")).strip()
            title = str(item.get("title", "")).strip() or url
            snippet = str(item.get("description", "")).strip()
            if not url:
                continue
            results.append(
                SearchResult(
                    title=title,
                    url=url,
                    snippet=snippet,
                    source_type="web",
                    rank=idx,
                )
            )
            if len(results) >= max_results:
                break

        logger.info("Brave Search returned %d results", len(results))
        return results
