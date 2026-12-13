"""Final verdict synthesis strictly grounded in analyzed sources with numbered citations."""

from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from review_agent.llm import ClaudeClient, LLMError
from review_agent.schemas import (
    CitedClaim,
    FinalReview,
    ProductQuery,
    SourceAnalysis,
    SourceReference,
)

logger = logging.getLogger(__name__)

SYNTHESIS_PROMPT = """You are a rigorous consumer-review editor synthesizing multiple analyzed sources into one final buyer verdict.

CRITICAL RULES:
1. Do NOT invent facts, specs, prices, battery numbers, or claims. Use ONLY the provided
   source analyses below.
2. Cite sources by number for EVERY claim in top_pros, top_cons, who_should_buy, and
   who_should_skip using the source_numbers array (e.g., [1, 3]). Every number in
   source_numbers MUST be one of the numbered sources provided.
3. Weight independent reviews more heavily than sources flagged as sponsored or
   affiliate-heavy, and note any sponsorship bias or limited sample size in caveats.
4. Score the product out of 10 (0.0 to 10.0) reflecting the consensus across the
   provided sources, balanced by the buyer's focus areas."""


class _SynthesisPayload(BaseModel):
    """Internal LLM payload schema for verdict synthesis."""

    score: float = Field(ge=0.0, le=10.0)
    verdict_summary: str = Field(min_length=1)
    top_pros: list[CitedClaim] = Field(default_factory=list)
    top_cons: list[CitedClaim] = Field(default_factory=list)
    who_should_buy: list[CitedClaim] = Field(default_factory=list)
    who_should_skip: list[CitedClaim] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)


def _format_analyses_for_prompt(analyses: list[SourceAnalysis]) -> str:
    """Render numbered source analyses into a structured prompt block."""
    sections: list[str] = []
    for item in analyses:
        sponsorship_line = (
            f"Sponsored/Affiliate Flag: YES ({'; '.join(item.sponsorship_signals) or 'signals detected'})"
            if item.is_sponsored_or_affiliate
            else "Sponsored/Affiliate Flag: No"
        )
        pros_text = "\n".join(f"  - {p}" for p in item.pros) or "  - None mentioned"
        cons_text = "\n".join(f"  - {c}" for c in item.cons) or "  - None mentioned"
        sections.append(
            f"[Source #{item.source_index}] {item.source_title}\n"
            f"Type: {item.source_type} | URL: {item.source_url}\n"
            f"Sentiment: {item.sentiment} | {sponsorship_line}\n"
            f"Summary: {item.summary or 'N/A'}\n"
            f"Pros:\n{pros_text}\n"
            f"Cons:\n{cons_text}"
        )
    return "\n\n".join(sections)


def _validate_claims(claims: list[CitedClaim], valid_indices: set[int]) -> list[CitedClaim]:
    """Ensure every CitedClaim references only valid provided source numbers."""
    validated: list[CitedClaim] = []
    for entry in claims:
        valid_nums = [num for num in entry.source_numbers if num in valid_indices]
        if not valid_nums:
            raise LLMError(
                f"Synthesized claim {entry.claim!r} cited invalid source numbers "
                f"{entry.source_numbers}; valid sources are {sorted(valid_indices)}."
            )
        validated.append(CitedClaim(claim=entry.claim.strip(), source_numbers=valid_nums))
    return validated


def synthesize_review(
    product_query: ProductQuery,
    analyses: list[SourceAnalysis],
    llm_client: ClaudeClient,
) -> FinalReview:
    """Synthesize per-source analyses into a single cited FinalReview verdict.

    Args:
        product_query: Parsed product intent and buyer focus areas.
        analyses: Non-empty list of analyzed sources.
        llm_client: Configured ClaudeClient instance.

    Returns:
        FinalReview with score out of 10, cited pros/cons, buy/skip guidance, and
        numbered source references.

    Raises:
        ValueError: If analyses is empty.
        LLMError: If LLM generation fails or produces invalid citations.
    """
    if not analyses:
        raise ValueError("Cannot synthesize a review without at least one source analysis.")

    valid_indices = {a.source_index for a in analyses}
    focus_text = ", ".join(product_query.focus_areas) if product_query.focus_areas else "general quality and value"
    analyses_block = _format_analyses_for_prompt(analyses)

    user_prompt = (
        f"Product: {product_query.product_name}\n"
        f"Category: {product_query.category}\n"
        f"Buyer focus areas: {focus_text}\n"
        f"Valid source numbers: {sorted(valid_indices)}\n\n"
        "--- ANALYZED SOURCES ---\n"
        f"{analyses_block}\n"
        "--- END ANALYZED SOURCES ---"
    )

    logger.info(
        "Synthesizing final review for %r from %d source(s)",
        product_query.product_name,
        len(analyses),
    )
    payload = llm_client.complete_json(
        system_prompt=SYNTHESIS_PROMPT,
        user_prompt=user_prompt,
        schema=_SynthesisPayload,
    )

    references = [
        SourceReference(
            index=a.source_index,
            title=a.source_title,
            url=a.source_url,
            source_type=a.source_type,
            sentiment=a.sentiment,
            is_sponsored_or_affiliate=a.is_sponsored_or_affiliate,
        )
        for a in sorted(analyses, key=lambda item: item.source_index)
    ]

    return FinalReview(
        product_name=product_query.product_name,
        category=product_query.category,
        score=round(payload.score, 1),
        verdict_summary=payload.verdict_summary.strip(),
        top_pros=_validate_claims(payload.top_pros, valid_indices),
        top_cons=_validate_claims(payload.top_cons, valid_indices),
        who_should_buy=_validate_claims(payload.who_should_buy, valid_indices),
        who_should_skip=_validate_claims(payload.who_should_skip, valid_indices),
        sources=references,
        caveats=[c.strip() for c in payload.caveats if c.strip()],
    )
