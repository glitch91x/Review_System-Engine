"""End-to-end pipeline unit tests with mocked HTTP fetching and Claude responses."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from review_agent.config import Settings
from review_agent.fetch import FetchResult
from review_agent.llm import LLMError
from review_agent.pipeline import PipelineError, WebSourceCollector, run_review_pipeline
from review_agent.schemas import CitedClaim, SearchResult


def _make_html(words: int = 80, text: str = "Great battery life and comfortable fit.") -> str:
    filler = " ".join(["review"] * words)
    return f"<html><body><article><h1>Product Review</h1><p>{text} {filler}</p></article></body></html>"


def test_pipeline_skips_failed_and_short_sources_and_succeeds(tmp_path: Path) -> None:
    settings = Settings(
        anthropic_api_key="a-key",
        brave_api_key="b-key",
        max_sources=2,
        max_words_per_source=100,
        cache_dir=tmp_path / "cache",
    )

    search_provider = MagicMock()
    search_provider.name = "brave"
    search_provider.search.return_value = [
        SearchResult(title="Paywalled", url="https://paywall.example/1", rank=1),
        SearchResult(title="Too Short", url="https://short.example/2", rank=2),
        SearchResult(title="Good One", url="https://good1.example/3", rank=3),
        SearchResult(title="Good Two", url="https://good2.example/4", rank=4),
    ]

    def fake_fetch(url: str) -> FetchResult:
        if "paywall" in url:
            return FetchResult(url=url, status_code=403, error="Access blocked (HTTP 403)")
        if "short" in url:
            return FetchResult(
                url=url,
                status_code=200,
                html="<html><body><article><p>Too short.</p></article></body></html>",
            )
        return FetchResult(url=url, status_code=200, html=_make_html(80))

    llm = MagicMock()
    llm.model = "claude-sonnet-5-5"
    llm.complete_json.side_effect = [
        MagicMock(
            product_name="Sony WH-1000XM5",
            category="headphones",
            focus_areas=["ANC", "comfort"],
            search_query="Sony WH-1000XM5 review",
        ),
        MagicMock(
            pros=["Great ANC"],
            cons=["Pricey"],
            sentiment="positive",
            is_sponsored_or_affiliate=False,
            sponsorship_signals=[],
            summary="Solid review 1.",
        ),
        MagicMock(
            pros=["Comfortable"],
            cons=["No folding"],
            sentiment="positive",
            is_sponsored_or_affiliate=False,
            sponsorship_signals=[],
            summary="Solid review 2.",
        ),
        MagicMock(
            score=8.8,
            verdict_summary="Excellent headphones across both sources.",
            top_pros=[CitedClaim(claim="Great ANC", source_numbers=[1])],
            top_cons=[CitedClaim(claim="Does not fold", source_numbers=[2])],
            who_should_buy=[CitedClaim(claim="Commuters", source_numbers=[1, 2])],
            who_should_skip=[CitedClaim(claim="Budget buyers", source_numbers=[1])],
            caveats=[],
        ),
    ]

    collector = WebSourceCollector(
        search_provider,
        max_words_per_source=settings.max_words_per_source,
        fetch_fn=fake_fetch,
    )

    review = run_review_pipeline(
        "Sony WH-1000XM5",
        settings,
        llm_client=llm,
        collectors=[collector],
        use_cache=False,
    )

    assert review.product_name == "Sony WH-1000XM5"
    assert review.score == 8.8
    assert [s.url for s in review.sources] == [
        "https://good1.example/3",
        "https://good2.example/4",
    ]
    assert [s.index for s in review.sources] == [1, 2]


def test_pipeline_raises_on_empty_search_results(tmp_path: Path) -> None:
    settings = Settings(
        anthropic_api_key="a-key",
        brave_api_key="b-key",
        cache_dir=tmp_path / "cache",
    )
    search_provider = MagicMock()
    search_provider.name = "brave"
    search_provider.search.return_value = []

    llm = MagicMock()
    llm.model = "claude-sonnet-5-5"
    llm.complete_json.return_value = MagicMock(
        product_name="Nonexistent Widget",
        category="gadgets",
        focus_areas=[],
        search_query="Nonexistent Widget review",
    )

    with pytest.raises(PipelineError, match="No review results found"):
        run_review_pipeline(
            "Nonexistent Widget",
            settings,
            llm_client=llm,
            search_provider=search_provider,
            use_cache=False,
        )


def test_pipeline_continues_if_one_source_analysis_fails(tmp_path: Path) -> None:
    settings = Settings(
        anthropic_api_key="a-key",
        brave_api_key="b-key",
        max_sources=2,
        cache_dir=tmp_path / "cache",
    )
    search_provider = MagicMock()
    search_provider.name = "brave"
    search_provider.search.return_value = [
        SearchResult(title="One", url="https://one.example", rank=1),
        SearchResult(title="Two", url="https://two.example", rank=2),
    ]

    collector = WebSourceCollector(
        search_provider,
        fetch_fn=lambda url: FetchResult(url=url, status_code=200, html=_make_html(80)),
    )

    llm = MagicMock()
    llm.model = "claude-sonnet-5-5"
    llm.complete_json.side_effect = [
        MagicMock(
            product_name="Sony WH-1000XM5",
            category="headphones",
            focus_areas=["ANC"],
            search_query="Sony WH-1000XM5 review",
        ),
        LLMError("bad json for source 1"),
        MagicMock(
            pros=["Great sound"],
            cons=["Expensive"],
            sentiment="positive",
            is_sponsored_or_affiliate=False,
            sponsorship_signals=[],
            summary="Worth it.",
        ),
        MagicMock(
            score=8.5,
            verdict_summary="Good overall.",
            top_pros=[CitedClaim(claim="Great sound", source_numbers=[2])],
            top_cons=[CitedClaim(claim="Expensive", source_numbers=[2])],
            who_should_buy=[],
            who_should_skip=[],
            caveats=[],
        ),
    ]

    review = run_review_pipeline(
        "Sony WH-1000XM5",
        settings,
        llm_client=llm,
        collectors=[collector],
        use_cache=False,
    )
    assert len(review.sources) == 1
    assert review.sources[0].index == 2


def test_pipeline_reuses_disk_cache_on_repeat_run(tmp_path: Path) -> None:
    from review_agent.cache import DiskCache

    settings = Settings(
        anthropic_api_key="a-key",
        brave_api_key="b-key",
        max_sources=1,
        cache_dir=tmp_path / "cache",
    )
    search_provider = MagicMock()
    search_provider.name = "brave"
    search_provider.search.return_value = [
        SearchResult(title="One", url="https://cached.example", rank=1),
    ]
    fetch_calls = 0

    def fake_fetch(url: str) -> FetchResult:
        nonlocal fetch_calls
        fetch_calls += 1
        return FetchResult(url=url, status_code=200, html=_make_html(80))

    llm = MagicMock()
    llm.model = "claude-sonnet-5-5"
    llm.complete_json.side_effect = [
        MagicMock(
            product_name="Sony WH-1000XM5",
            category="headphones",
            focus_areas=["ANC"],
            search_query="Sony WH-1000XM5 review",
        ),
        MagicMock(
            pros=["Great sound"],
            cons=["Expensive"],
            sentiment="positive",
            is_sponsored_or_affiliate=False,
            sponsorship_signals=[],
            summary="Worth it.",
        ),
        MagicMock(
            score=8.7,
            verdict_summary="Cached verdict.",
            top_pros=[CitedClaim(claim="Great sound", source_numbers=[1])],
            top_cons=[CitedClaim(claim="Expensive", source_numbers=[1])],
            who_should_buy=[],
            who_should_skip=[],
            caveats=[],
        ),
    ]

    cache = DiskCache(settings.cache_dir)
    collector = WebSourceCollector(search_provider, fetch_fn=fake_fetch, cache=cache)

    first = run_review_pipeline(
        "Sony WH-1000XM5",
        settings,
        llm_client=llm,
        collectors=[collector],
        cache=cache,
    )
    second = run_review_pipeline(
        "Sony WH-1000XM5",
        settings,
        llm_client=llm,
        collectors=[collector],
        cache=cache,
    )

    assert first == second
    assert search_provider.search.call_count == 1
    assert fetch_calls == 1
    assert llm.complete_json.call_count == 3
