"""End-to-end review pipeline orchestration with extensible source collectors."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import Protocol

from review_agent.analyze import analyze_source
from review_agent.config import Settings, validate_api_keys
from review_agent.extract import ExtractionResult, extract_text
from review_agent.fetch import FetchResult, fetch_page
from review_agent.llm import ClaudeClient, LLMError
from review_agent.query import extract_product_intent
from review_agent.schemas import FinalReview, ProductQuery, SourceAnalysis, SourceContent
from review_agent.search import SearchProvider, create_search_provider
from review_agent.synthesize import synthesize_review

logger = logging.getLogger(__name__)


class PipelineError(Exception):
    """Raised when the review pipeline cannot produce a valid review."""


class SourceCollector(Protocol):
    """Extension point for gathering review text from any source medium.

    Future collectors (e.g. YouTube transcripts or Chrome extension captures)
    can implement this protocol and plug directly into run_review_pipeline
    without rewriting analysis or synthesis.
    """

    source_type: str

    def collect(
        self,
        product_query: ProductQuery,
        max_sources: int,
        *,
        start_index: int = 1,
    ) -> tuple[list[SourceContent], int]:
        """Collect extracted review sources up to max_sources.

        Returns:
            Tuple of (collected SourceContent list, total candidate count inspected).
        """


class WebSourceCollector:
    """Default SourceCollector that searches the web, fetches pages, and extracts text."""

    source_type = "web"

    def __init__(
        self,
        search_provider: SearchProvider,
        *,
        max_words_per_source: int = 1500,
        fetch_fn: Callable[[str], FetchResult] = fetch_page,
        extract_fn: Callable[..., ExtractionResult] = extract_text,
    ) -> None:
        self._search_provider = search_provider
        self._max_words_per_source = max_words_per_source
        self._fetch_fn = fetch_fn
        self._extract_fn = extract_fn

    def collect(
        self,
        product_query: ProductQuery,
        max_sources: int,
        *,
        start_index: int = 1,
    ) -> tuple[list[SourceContent], int]:
        """Search for web reviews and return up to max_sources usable pages."""
        search_query = product_query.search_query or f"{product_query.product_name} review"
        candidate_limit = min(20, max(max_sources * 3, max_sources + 2))
        candidates = self._search_provider.search(search_query, max_results=candidate_limit)

        if not candidates:
            logger.warning("Search provider %s returned 0 results for %r", self._search_provider.name, search_query)
            return [], 0

        collected: list[SourceContent] = []
        seen_urls: set[str] = set()
        next_index = start_index

        for candidate in candidates:
            if len(collected) >= max_sources:
                break
            if candidate.url in seen_urls:
                continue
            seen_urls.add(candidate.url)

            fetch_result = self._fetch_fn(candidate.url)
            if not fetch_result.ok or fetch_result.html is None:
                logger.info("Skipping %s: %s", candidate.url, fetch_result.error or "fetch failed")
                continue

            extract_result = self._extract_fn(
                fetch_result.html,
                url=candidate.url,
                max_words=self._max_words_per_source,
            )
            if not extract_result.ok or extract_result.text is None:
                logger.info(
                    "Skipping %s: %s",
                    candidate.url,
                    extract_result.error or "extraction failed",
                )
                continue

            collected.append(
                SourceContent(
                    index=next_index,
                    title=candidate.title,
                    url=candidate.url,
                    source_type=candidate.source_type or self.source_type,
                    text=extract_result.text,
                    word_count=extract_result.word_count,
                )
            )
            next_index += 1

        return collected, len(candidates)


def run_review_pipeline(
    raw_query: str,
    settings: Settings,
    *,
    llm_client: ClaudeClient | None = None,
    search_provider: SearchProvider | None = None,
    collectors: Sequence[SourceCollector] | None = None,
) -> FinalReview:
    """Execute the full product review pipeline from query to cited verdict.

    Args:
        raw_query: User's product query string.
        settings: Validated runtime settings.
        llm_client: Optional pre-built ClaudeClient (created from settings if omitted).
        search_provider: Optional SearchProvider (created from settings if omitted).
        collectors: Optional sequence of SourceCollector instances. Defaults to WebSourceCollector.

    Returns:
        FinalReview containing score, cited pros/cons, buy/skip guidance, and sources.

    Raises:
        ConfigError: If required API keys are missing when building default clients.
        PipelineError: If no sources can be found, extracted, or analyzed.
        LLMError: If intent extraction or final synthesis fails.
    """
    if llm_client is None or (collectors is None and search_provider is None):
        validate_api_keys(settings)

    active_llm = llm_client or ClaudeClient(
        api_key=settings.anthropic_api_key,
        model=settings.claude_model,
    )

    if collectors is not None:
        active_collectors = list(collectors)
    else:
        active_provider = search_provider or create_search_provider(settings)
        active_collectors = [
            WebSourceCollector(
                active_provider,
                max_words_per_source=settings.max_words_per_source,
            )
        ]

    product_query = extract_product_intent(raw_query, active_llm)

    all_sources: list[SourceContent] = []
    total_candidates = 0
    for collector in active_collectors:
        remaining = settings.max_sources - len(all_sources)
        if remaining <= 0:
            break
        sources, candidates_seen = collector.collect(
            product_query,
            remaining,
            start_index=len(all_sources) + 1,
        )
        all_sources.extend(sources)
        total_candidates += candidates_seen

    if total_candidates == 0:
        raise PipelineError(
            f"No review results found for {product_query.product_name!r}. "
            "Try a broader product name or check your search provider."
        )

    if not all_sources:
        raise PipelineError(
            f"Found {total_candidates} candidate page(s) for {product_query.product_name!r}, "
            "but none could be downloaded and extracted with enough readable text."
        )

    analyses: list[SourceAnalysis] = []
    for source in all_sources:
        try:
            analysis = analyze_source(source, product_query, active_llm)
            analyses.append(analysis)
        except LLMError as exc:
            logger.warning("Skipping analysis for source #%d (%s): %s", source.index, source.url, exc)

    if not analyses:
        raise PipelineError(
            f"Collected {len(all_sources)} source(s) for {product_query.product_name!r}, "
            "but analysis failed for every source."
        )

    return synthesize_review(product_query, analyses, active_llm)
