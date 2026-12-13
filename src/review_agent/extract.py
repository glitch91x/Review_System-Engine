"""Readable text extraction via trafilatura with word-limit trimming."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import trafilatura

logger = logging.getLogger(__name__)

DEFAULT_MIN_WORDS = 50


@dataclass(frozen=True)
class ExtractionResult:
    """Outcome of extracting readable article text from HTML."""

    text: str | None = None
    word_count: int = 0
    truncated: bool = False
    error: str | None = None

    @property
    def ok(self) -> bool:
        """Return True when usable text meeting the minimum length was extracted."""
        return bool(self.text)


def trim_to_words(text: str, max_words: int) -> tuple[str, int, bool]:
    """Normalize whitespace and trim text to at most max_words words.

    Args:
        text: Raw extracted text.
        max_words: Maximum number of whitespace-delimited words to retain.

    Returns:
        Tuple of (trimmed_text, word_count, was_truncated).
    """
    if max_words < 1:
        raise ValueError(f"max_words must be >= 1, got {max_words}.")
    words = text.split()
    total = len(words)
    if total <= max_words:
        return " ".join(words), total, False
    return " ".join(words[:max_words]), max_words, True


def extract_text(
    html: str,
    *,
    url: str | None = None,
    max_words: int = 1500,
    min_words: int = DEFAULT_MIN_WORDS,
) -> ExtractionResult:
    """Extract main readable content from HTML and enforce length bounds.

    Args:
        html: Raw HTML document string.
        url: Optional source URL passed to trafilatura for metadata/canonical hints.
        max_words: Maximum word count to keep per source.
        min_words: Minimum word count required to treat a page as a valid review.

    Returns:
        ExtractionResult with cleaned text or an error explanation when unusable.
    """
    if not html or not html.strip():
        return ExtractionResult(error="Empty HTML input")

    try:
        extracted = trafilatura.extract(
            html,
            url=url,
            include_comments=False,
            include_tables=True,
        )
    except Exception as exc:
        logger.warning("Trafilatura extraction failed for %s: %s", url or "<unknown>", exc)
        return ExtractionResult(error=f"Extraction failed: {exc}")

    if not extracted or not extracted.strip():
        return ExtractionResult(error="No readable text extracted from HTML")

    cleaned, count, truncated = trim_to_words(extracted, max_words=max_words)
    if count < min_words:
        return ExtractionResult(
            word_count=count,
            error=f"Too little readable text ({count} words < {min_words} minimum)",
        )

    logger.debug(
        "Extracted %d words%s from %s",
        count,
        " (truncated)" if truncated else "",
        url or "<unknown>",
    )
    return ExtractionResult(text=cleaned, word_count=count, truncated=truncated)
