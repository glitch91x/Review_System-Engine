"""Unit tests for Brave, SerpAPI, and search provider factory."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
import requests

from review_agent.config import Settings
from review_agent.search import (
    BraveSearchProvider,
    SearchError,
    SerpAPISearchProvider,
    create_search_provider,
)


def _mock_response(status_code: int = 200, json_data: Any = None, text: str = "") -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


def test_brave_search_success() -> None:
    session = MagicMock()
    session.get.return_value = _mock_response(
        200,
        {
            "web": {
                "results": [
                    {
                        "title": "WH-1000XM5 Review",
                        "url": "https://example.com/xm5",
                        "description": "Great ANC headphones",
                    },
                    {"title": "Missing URL", "url": "", "description": "Skip"},
                ]
            }
        },
    )

    provider = BraveSearchProvider(api_key="brave-key", session=session)
    results = provider.search("Sony WH-1000XM5 review", max_results=5)

    assert len(results) == 1
    assert results[0].title == "WH-1000XM5 Review"
    assert results[0].url == "https://example.com/xm5"
    assert results[0].source_type == "web"
    assert results[0].rank == 1


def test_brave_search_empty_results() -> None:
    session = MagicMock()
    session.get.return_value = _mock_response(200, {"web": {"results": []}})
    provider = BraveSearchProvider(api_key="brave-key", session=session)
    assert provider.search("unknown-xyz-product", max_results=5) == []


def test_brave_search_unauthorized_raises_search_error() -> None:
    session = MagicMock()
    session.get.return_value = _mock_response(401, text="Unauthorized")
    provider = BraveSearchProvider(api_key="bad-key", session=session)
    with pytest.raises(SearchError, match="BRAVE_API_KEY"):
        provider.search("Sony WH-1000XM5")


def test_serpapi_search_success_and_error_payload() -> None:
    session = MagicMock()
    session.get.return_value = _mock_response(
        200,
        {
            "organic_results": [
                {
                    "title": "SoundGuys Review",
                    "link": "https://soundguys.example/xm5",
                    "snippet": "Detailed test",
                }
            ]
        },
    )
    provider = SerpAPISearchProvider(api_key="serp-key", session=session)
    results = provider.search("Sony WH-1000XM5", max_results=3)
    assert len(results) == 1
    assert results[0].url == "https://soundguys.example/xm5"

    session.get.return_value = _mock_response(200, {"error": "Invalid API key"})
    with pytest.raises(SearchError, match="Invalid API key"):
        provider.search("Sony WH-1000XM5")


def test_search_network_exception_raises_search_error() -> None:
    session = MagicMock()
    session.get.side_effect = requests.Timeout("timed out")
    provider = BraveSearchProvider(api_key="brave-key", session=session)
    with pytest.raises(SearchError, match="failed"):
        provider.search("Sony WH-1000XM5")


def test_provider_factory_selects_configured_backend() -> None:
    brave_settings = Settings(
        anthropic_api_key="a",
        search_provider="brave",
        brave_api_key="b-key",
    )
    assert isinstance(create_search_provider(brave_settings), BraveSearchProvider)

    serp_settings = Settings(
        anthropic_api_key="a",
        search_provider="serpapi",
        serpapi_api_key="s-key",
    )
    assert isinstance(create_search_provider(serp_settings), SerpAPISearchProvider)
