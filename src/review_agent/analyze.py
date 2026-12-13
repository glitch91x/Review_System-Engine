"""Per-source review analysis with sponsorship detection and strict source grounding."""

from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from review_agent.llm import ClaudeClient
from review_agent.schemas import (
    ProductQuery,
    SentimentLabel,
    SourceAnalysis,
    SourceContent,
)

logger = logging.getLogger(__name__)

SOURCE_ANALYSIS_PROMPT = """You are an objective consumer-product analyst evaluating a single review source.

CRITICAL RULES:
1. Use ONLY the provided source text. Do NOT use outside knowledge, prior model memory,
   or assumptions about this product. If a detail is not in the provided text, omit it.
2. Flag sponsored or affiliate-heavy content: inspect the text carefully for sponsorship
   disclosures, free review units, paid placements, promo codes, "we may earn a commission"
   disclaimers, or overly promotional language paired with affiliate links. Set
   is_sponsored_or_affiliate=true when such signals appear and list the exact evidence
   phrases in sponsorship_signals.
3. Extract concrete pros and cons explicitly stated in the text, paying special attention to
   the buyer's focus areas when mentioned.
4. Classify overall sentiment of this source as one of:
   "positive", "mixed", "negative", or "neutral".
5. Write a concise 1-2 sentence summary capturing this source's main verdict."""


class _SourceAnalysisPayload(BaseModel):
    """Internal LLM payload schema for single-source analysis."""

    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)
    sentiment: SentimentLabel = "neutral"
    is_sponsored_or_affiliate: bool = False
    sponsorship_signals: list[str] = Field(default_factory=list)
    summary: str = ""


def analyze_source(
    source: SourceContent,
    product_query: ProductQuery,
    llm_client: ClaudeClient,
) -> SourceAnalysis:
    """Analyze a single extracted review source using Claude.

    Args:
        source: Extracted content and metadata for one numbered source.
        product_query: Structured product query providing product and buyer priorities.
        llm_client: Configured ClaudeClient instance.

    Returns:
        SourceAnalysis with extracted pros, cons, sentiment, sponsorship flags, and
        deterministic source attribution.

    Raises:
        LLMError: If the LLM request or schema validation fails.
    """
    focus_text = ", ".join(product_query.focus_areas) if product_query.focus_areas else "general quality and value"
    user_prompt = (
        f"Product: {product_query.product_name}\n"
        f"Category: {product_query.category}\n"
        f"Buyer focus areas: {focus_text}\n"
        f"Source #{source.index} ({source.source_type}): {source.title}\n"
        f"URL: {source.url}\n\n"
        "--- BEGIN SOURCE TEXT ---\n"
        f"{source.text}\n"
        "--- END SOURCE TEXT ---"
    )

    logger.info("Analyzing source #%d: %s", source.index, source.url)
    payload = llm_client.complete_json(
        system_prompt=SOURCE_ANALYSIS_PROMPT,
        user_prompt=user_prompt,
        schema=_SourceAnalysisPayload,
    )

    analysis = SourceAnalysis(
        source_index=source.index,
        source_title=source.title,
        source_url=source.url,
        source_type=source.source_type,
        pros=[p.strip() for p in payload.pros if p.strip()],
        cons=[c.strip() for c in payload.cons if c.strip()],
        sentiment=payload.sentiment,
        is_sponsored_or_affiliate=payload.is_sponsored_or_affiliate,
        sponsorship_signals=[s.strip() for s in payload.sponsorship_signals if s.strip()],
        summary=payload.summary.strip(),
    )
    logger.debug(
        "Source #%d sentiment=%s sponsored=%s pros=%d cons=%d",
        analysis.source_index,
        analysis.sentiment,
        analysis.is_sponsored_or_affiliate,
        len(analysis.pros),
        len(analysis.cons),
    )
    return analysis
