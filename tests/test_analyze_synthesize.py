"""Unit tests for query, per-source analysis, and final synthesis."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from review_agent.analyze import SOURCE_ANALYSIS_PROMPT, analyze_source
from review_agent.llm import LLMError
from review_agent.query import extract_product_intent
from review_agent.schemas import CitedClaim, ProductQuery, SourceAnalysis, SourceContent
from review_agent.synthesize import SYNTHESIS_PROMPT, synthesize_review


def test_extract_product_intent_populates_product_query() -> None:
    llm = MagicMock()
    llm.complete_json.return_value = MagicMock(
        product_name="Sony WH-1000XM5",
        category="wireless noise-canceling headphones",
        focus_areas=["ANC", "comfort", "battery life"],
        search_query="Sony WH-1000XM5 review",
    )

    result = extract_product_intent("Sony WH-1000XM5 for flights", llm)
    assert result.raw_query == "Sony WH-1000XM5 for flights"
    assert result.product_name == "Sony WH-1000XM5"
    assert "ANC" in result.focus_areas


def test_analyze_source_attaches_metadata_and_sponsorship_flag() -> None:
    llm = MagicMock()
    llm.complete_json.return_value = MagicMock(
        pros=["Excellent noise cancellation"],
        cons=["Does not fold flat"],
        sentiment="positive",
        is_sponsored_or_affiliate=True,
        sponsorship_signals=["We may earn an affiliate commission"],
        summary="Strong ANC with minor portability trade-offs.",
    )
    pq = ProductQuery(
        raw_query="Sony WH-1000XM5",
        product_name="Sony WH-1000XM5",
        category="headphones",
        focus_areas=["ANC"],
    )
    src = SourceContent(
        index=2,
        title="AudioBlog",
        url="https://audioblog.example/xm5",
        source_type="web",
        text="We may earn an affiliate commission. Great ANC but does not fold flat.",
        word_count=12,
    )

    analysis = analyze_source(src, pq, llm)
    assert "affiliate" in SOURCE_ANALYSIS_PROMPT.lower()
    assert "ONLY the provided source text" in SOURCE_ANALYSIS_PROMPT
    assert analysis.source_index == 2
    assert analysis.source_url == "https://audioblog.example/xm5"
    assert analysis.is_sponsored_or_affiliate is True
    assert analysis.sponsorship_signals == ["We may earn an affiliate commission"]


def test_synthesize_review_validates_citations_and_attaches_sources() -> None:
    pq = ProductQuery(
        raw_query="Sony WH-1000XM5",
        product_name="Sony WH-1000XM5",
        category="headphones",
        focus_areas=["ANC"],
    )
    analyses = [
        SourceAnalysis(
            source_index=1,
            source_title="Review One",
            source_url="https://one.example",
            pros=["Top-tier ANC"],
            cons=["Warm earcups"],
            sentiment="positive",
            summary="Great ANC.",
        ),
        SourceAnalysis(
            source_index=2,
            source_title="Review Two",
            source_url="https://two.example",
            pros=["Clear call quality"],
            cons=["Pricey"],
            sentiment="mixed",
            is_sponsored_or_affiliate=True,
            summary="Good mic, high price.",
        ),
    ]

    llm = MagicMock()
    llm.complete_json.return_value = MagicMock(
        score=8.6,
        verdict_summary="Strong ANC headphones with minor comfort and price caveats.",
        top_pros=[CitedClaim(claim="Top-tier ANC", source_numbers=[1])],
        top_cons=[CitedClaim(claim="Expensive", source_numbers=[2])],
        who_should_buy=[CitedClaim(claim="Frequent flyers", source_numbers=[1])],
        who_should_skip=[CitedClaim(claim="Budget shoppers", source_numbers=[2])],
        caveats=["Source 2 contains affiliate links."],
    )

    review = synthesize_review(pq, analyses, llm)
    assert "Do NOT invent facts" in SYNTHESIS_PROMPT
    assert review.score == 8.6
    assert len(review.sources) == 2
    assert review.sources[1].is_sponsored_or_affiliate is True


def test_synthesize_review_rejects_hallucinated_source_numbers() -> None:
    pq = ProductQuery(
        raw_query="Sony WH-1000XM5",
        product_name="Sony WH-1000XM5",
        category="headphones",
    )
    analyses = [
        SourceAnalysis(
            source_index=1,
            source_title="Review One",
            source_url="https://one.example",
            pros=["Great ANC"],
            cons=[],
            sentiment="positive",
        )
    ]
    llm = MagicMock()
    llm.complete_json.return_value = MagicMock(
        score=8.0,
        verdict_summary="Summary",
        top_pros=[CitedClaim(claim="Claim", source_numbers=[99])],
        top_cons=[],
        who_should_buy=[],
        who_should_skip=[],
        caveats=[],
    )

    with pytest.raises(LLMError, match="invalid source numbers"):
        synthesize_review(pq, analyses, llm)
