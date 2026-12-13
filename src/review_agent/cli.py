"""Argparse CLI entry point and terminal formatting for review-agent."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from review_agent.config import ConfigError, SUPPORTED_SEARCH_PROVIDERS, load_settings
from review_agent.llm import LLMError
from review_agent.pipeline import PipelineError, run_review_pipeline
from review_agent.schemas import CitedClaim, FinalReview
from review_agent.search import SearchError


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="review-agent",
        description="Research product reviews across the web and synthesize a cited buyer verdict.",
    )
    parser.add_argument(
        "query",
        nargs="+",
        help="Product name or buyer query (e.g. \"Sony WH-1000XM5\").",
    )
    parser.add_argument(
        "--max-sources",
        type=int,
        default=None,
        help="Maximum number of review sources to analyze (overrides MAX_SOURCES).",
    )
    parser.add_argument(
        "--provider",
        choices=SUPPORTED_SEARCH_PROVIDERS,
        default=None,
        help="Search API provider to use (overrides SEARCH_PROVIDER).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the final verdict as formatted JSON.",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass the disk cache for this run.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable informational progress logs on stderr.",
    )
    return parser


def _format_claims(claims: list[CitedClaim]) -> list[str]:
    """Format a list of CitedClaim entries with inline [1, 2] source tags."""
    if not claims:
        return ["  - None noted"]
    lines: list[str] = []
    for item in claims:
        refs = ", ".join(str(num) for num in item.source_numbers)
        lines.append(f"  - {item.claim} [{refs}]")
    return lines


def format_review(review: FinalReview) -> str:
    """Format a FinalReview into a clean, readable terminal report."""
    lines: list[str] = [
        "=" * 72,
        f"{review.product_name} ({review.category})",
        f"Verdict Score: {review.score:.1f} / 10",
        "=" * 72,
        "",
        "Summary:",
        f"  {review.verdict_summary}",
        "",
        "Top Pros:",
        *_format_claims(review.top_pros),
        "",
        "Top Cons:",
        *_format_claims(review.top_cons),
        "",
        "Who Should Buy:",
        *_format_claims(review.who_should_buy),
        "",
        "Who Should Skip:",
        *_format_claims(review.who_should_skip),
    ]

    if review.caveats:
        lines.extend(["", "Caveats:"])
        lines.extend(f"  - {caveat}" for caveat in review.caveats)

    lines.extend(["", "Sources:"])
    for src in review.sources:
        badge = " [SPONSORED/AFFILIATE]" if src.is_sponsored_or_affiliate else ""
        lines.append(
            f"  [{src.index}] {src.title} ({src.sentiment}){badge}\n      {src.url}"
        )

    lines.append("=" * 72)
    return "\n".join(lines)


def _configure_logging(verbose: bool) -> None:
    """Configure root logging for CLI execution."""
    level = logging.INFO if verbose else logging.WARNING
    logging.basicConfig(
        level=level,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning a process exit code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    _configure_logging(args.verbose)

    raw_query = " ".join(args.query).strip()
    if not raw_query:
        print("Error: Please provide a non-empty product query.", file=sys.stderr)
        return 1

    try:
        settings = load_settings(
            require_keys=True,
            search_provider_override=args.provider,
            max_sources_override=args.max_sources,
        )
        review = run_review_pipeline(raw_query, settings, use_cache=not args.no_cache)
    except (ConfigError, SearchError, LLMError, PipelineError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(review.model_dump_json(indent=2))
    else:
        print(format_review(review))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
