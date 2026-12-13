"""Product intent extraction from user queries using Claude."""

from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from review_agent.llm import ClaudeClient
from review_agent.schemas import ProductQuery

logger = logging.getLogger(__name__)

QUERY_EXTRACTION_PROMPT = """You are an expert product research assistant.
Given a user's product query, extract:
1. product_name: The clean, canonical product name (e.g., "Sony WH-1000XM5").
2. category: The product category (e.g., "wireless noise-canceling headphones").
3. focus_areas: 3 to 6 key criteria a buyer in this category cares most about
   (incorporating any priorities mentioned by the user, plus essential category dimensions
   such as comfort, battery life, build quality, value, reliability, etc.).
4. search_query: A concise web search query designed to find thorough, independent reviews
   of this exact product (include the word "review").

Keep values accurate to the user's input and do not invent model numbers the user did not specify."""


class _ProductIntentPayload(BaseModel):
    """Internal LLM payload schema for product intent extraction."""

    product_name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    focus_areas: list[str] = Field(default_factory=list)
    search_query: str = ""


def extract_product_intent(raw_query: str, llm_client: ClaudeClient) -> ProductQuery:
    """Extract normalized product name, category, and buyer focus areas via LLM.

    Args:
        raw_query: Raw product query string provided by the user.
        llm_client: Configured ClaudeClient instance.

    Returns:
        Validated ProductQuery populated with product metadata and search query.

    Raises:
        ValueError: If raw_query is empty.
        LLMError: If the LLM call or JSON validation fails.
    """
    cleaned = raw_query.strip()
    if not cleaned:
        raise ValueError("Product query cannot be empty.")

    logger.info("Extracting product intent for query: %r", cleaned)
    user_prompt = f"User product query: {cleaned}"
    payload = llm_client.complete_json(
        system_prompt=QUERY_EXTRACTION_PROMPT,
        user_prompt=user_prompt,
        schema=_ProductIntentPayload,
    )

    product_name = payload.product_name.strip()
    search_query = payload.search_query.strip() or f"{product_name} review"
    focus_areas = [item.strip() for item in payload.focus_areas if item.strip()]

    result = ProductQuery(
        raw_query=cleaned,
        product_name=product_name,
        category=payload.category.strip(),
        focus_areas=focus_areas,
        search_query=search_query,
    )
    logger.info(
        "Extracted product=%r category=%r focus_areas=%d",
        result.product_name,
        result.category,
        len(result.focus_areas),
    )
    return result
