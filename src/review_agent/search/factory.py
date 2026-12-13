"""Factory for selecting the configured search provider."""

from __future__ import annotations

from review_agent.config import Settings
from review_agent.search.base import SearchError, SearchProvider
from review_agent.search.brave import BraveSearchProvider
from review_agent.search.serpapi import SerpAPISearchProvider


def create_search_provider(settings: Settings) -> SearchProvider:
    """Instantiate the SearchProvider specified by settings.search_provider.

    Args:
        settings: Application configuration containing provider choice and API keys.

    Returns:
        Configured SearchProvider instance.

    Raises:
        SearchError: If the configured provider is unsupported or its API key is missing.
    """
    provider = settings.search_provider.strip().lower()
    if provider == "brave":
        return BraveSearchProvider(api_key=settings.brave_api_key)
    if provider == "serpapi":
        return SerpAPISearchProvider(api_key=settings.serpapi_api_key)
    raise SearchError(
        f"Unsupported search provider {settings.search_provider!r}. Expected 'brave' or 'serpapi'."
    )
