"""SerpAPI search provider implementation."""

from __future__ import annotations

import logging
from typing import Any

import requests

from review_agent.schemas import SearchResult
from review_agent.search.base import SearchError, SearchProvider

logger = logging.getLogger(__name__)

SERPAPI_ENDPOINT = "https://serpapi.com/search.json"


class SerpAPISearchProvider(SearchProvider):
    """SearchProvider backed by SerpAPI Google search results."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout: float = 15.0,
        session: requests.Session | None = None,
    ) -> None:
        """Initialize the SerpAPI search provider.

        Args:
            api_key: SerpAPI secret key.
            timeout: HTTP request timeout in seconds.
            session: Optional requests.Session for connection reuse or testing.
        """
        if not api_key or not api_key.strip():
            raise SearchError(
                "Missing SERPAPI_API_KEY. Set SERPAPI_API_KEY in your .env file or environment."
            )
        self._api_key = api_key.strip()
        self._timeout = timeout
        self._session = session or requests.Session()

    @property
    def name(self) -> str:
        """Return the provider identifier."""
        return "serpapi"

    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        """Query SerpAPI and normalize organic search results."""
        cleaned_query = query.strip()
        if not cleaned_query:
            return []

        count = max(1, min(max_results, 20))
        params: dict[str, str | int] = {
            "engine": "google",
            "q": cleaned_query,
            "api_key": self._api_key,
            "num": count,
        }

        logger.info("Searching SerpAPI for %r (num=%d)", cleaned_query, count)
        try:
            response = self._session.get(
                SERPAPI_ENDPOINT,
                params=params,
                timeout=self._timeout,
            )
        except requests.RequestException as exc:
            raise SearchError(f"SerpAPI request failed: {exc}") from exc

        if response.status_code in (401, 403):
            raise SearchError(
                "SerpAPI rejected the request (invalid or unauthorized SERPAPI_API_KEY)."
            )
        if response.status_code == 429:
            raise SearchError("SerpAPI rate limit exceeded. Please retry later.")
        if response.status_code >= 400:
            raise SearchError(
                f"SerpAPI returned HTTP {response.status_code}: {response.text[:200]}"
            )

        try:
            payload: dict[str, Any] = response.json()
        except ValueError as exc:
            raise SearchError("SerpAPI returned invalid JSON.") from exc

        if isinstance(payload, dict) and payload.get("error"):
            raise SearchError(f"SerpAPI error: {payload['error']}")

        raw_results = payload.get("organic_results", [])
        if not isinstance(raw_results, list):
            logger.warning("Unexpected SerpAPI payload structure: %r", type(raw_results))
            return []

        results: list[SearchResult] = []
        for idx, item in enumerate(raw_results, start=1):
            if not isinstance(item, dict):
                continue
            url = str(item.get("link", "")).strip()
            title = str(item.get("title", "")).strip() or url
            snippet = str(item.get("snippet", "")).strip()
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

        logger.info("SerpAPI returned %d results", len(results))
        return results
