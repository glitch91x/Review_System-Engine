"""Pydantic schemas for review-agent data structures and validation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

SentimentLabel = Literal["positive", "mixed", "negative", "neutral"]


class ProductQuery(BaseModel):
    """Structured buyer intent extracted from a user's product query."""

    raw_query: str = Field(min_length=1, description="Original query typed by the user.")
    product_name: str = Field(min_length=1, description="Normalized product name.")
    category: str = Field(min_length=1, description="Product category.")
    focus_areas: list[str] = Field(
        default_factory=list,
        description="Key attributes and buyer priorities for this product category.",
    )
    search_query: str = Field(
        default="",
        description="Optimized web search query targeting independent reviews.",
    )

    @field_validator("raw_query", "product_name", "category", mode="before")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        if isinstance(value, str):
            value = value.strip()
        if not value:
            raise ValueError("Field must be a non-empty string.")
        return value


class SearchResult(BaseModel):
    """A candidate review source returned by a search provider."""

    title: str = Field(min_length=1)
    url: str = Field(min_length=1)
    snippet: str = ""
    source_type: str = Field(
        default="web",
        description="Origin type (e.g. 'web', or future 'youtube', 'chrome_extension').",
    )
    rank: int | None = Field(default=None, ge=1)


class SourceContent(BaseModel):
    """Extracted readable content for a single numbered review source."""

    index: int = Field(ge=1, description="1-based source citation number.")
    title: str = Field(min_length=1)
    url: str = Field(min_length=1)
    source_type: str = "web"
    text: str = Field(min_length=1)
    word_count: int = Field(ge=1)


class SourceAnalysis(BaseModel):
    """Structured analysis of a single review source."""

    source_index: int = Field(ge=1)
    source_title: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    source_type: str = "web"
    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)
    sentiment: SentimentLabel = "neutral"
    is_sponsored_or_affiliate: bool = False
    sponsorship_signals: list[str] = Field(default_factory=list)
    summary: str = ""


class CitedClaim(BaseModel):
    """A verdict claim paired with the 1-based source numbers that support it."""

    claim: str = Field(min_length=1)
    source_numbers: list[int] = Field(min_length=1)

    @field_validator("source_numbers")
    @classmethod
    def _unique_positive_sources(cls, value: list[int]) -> list[int]:
        cleaned: list[int] = []
        for num in value:
            if num < 1:
                raise ValueError(f"Source numbers must be >= 1, got {num}.")
            if num not in cleaned:
                cleaned.append(num)
        if not cleaned:
            raise ValueError("At least one source number is required.")
        return cleaned


class SourceReference(BaseModel):
    """Numbered source metadata included in the final review."""

    index: int = Field(ge=1)
    title: str = Field(min_length=1)
    url: str = Field(min_length=1)
    source_type: str = "web"
    sentiment: SentimentLabel = "neutral"
    is_sponsored_or_affiliate: bool = False


class FinalReview(BaseModel):
    """Synthesized buyer verdict with score, pros, cons, guidance, and citations."""

    product_name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    score: float = Field(ge=0.0, le=10.0)
    verdict_summary: str = Field(min_length=1)
    top_pros: list[CitedClaim] = Field(default_factory=list)
    top_cons: list[CitedClaim] = Field(default_factory=list)
    who_should_buy: list[CitedClaim] = Field(default_factory=list)
    who_should_skip: list[CitedClaim] = Field(default_factory=list)
    sources: list[SourceReference] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
