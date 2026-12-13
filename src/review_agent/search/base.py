"""Abstract search provider interface and shared search exceptions."""

from __future__ import annotations

from abc import ABC, abstractmethod

from review_agent.schemas import SearchResult


class SearchError(Exception):
    """Raised when a search provider fails due to configuration, auth, or API errors."""


class SearchProvider(ABC):
    """Common interface for web and future review search providers."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Return the canonical identifier of this search provider."""

    @abstractmethod
    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        """Search for review sources matching the given query.

        Args:
            query: Search query string.
            max_results: Maximum number of results to return.

        Returns:
            Ordered list of SearchResult items (may be empty).

        Raises:
            SearchError: On authentication failures, rate limits, or transport errors.
        """
