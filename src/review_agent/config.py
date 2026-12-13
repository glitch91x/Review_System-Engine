"""Configuration loading and validation for review-agent."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

DEFAULT_CLAUDE_MODEL = "claude-sonnet-5-5"
DEFAULT_SEARCH_PROVIDER = "brave"
SUPPORTED_SEARCH_PROVIDERS = ("brave", "serpapi")
DEFAULT_MAX_SOURCES = 5
DEFAULT_MAX_WORDS_PER_SOURCE = 1500
DEFAULT_CACHE_DIR = ".cache"


class ConfigError(Exception):
    """Raised when configuration values or required API keys are invalid or missing."""


@dataclass(frozen=True)
class Settings:
    """Validated runtime settings for review-agent."""

    anthropic_api_key: str
    claude_model: str = DEFAULT_CLAUDE_MODEL
    search_provider: str = DEFAULT_SEARCH_PROVIDER
    brave_api_key: str = ""
    serpapi_api_key: str = ""
    max_sources: int = DEFAULT_MAX_SOURCES
    max_words_per_source: int = DEFAULT_MAX_WORDS_PER_SOURCE
    cache_dir: Path = Path(DEFAULT_CACHE_DIR)

    @property
    def active_search_api_key(self) -> str:
        """Return the API key for the configured search provider."""
        if self.search_provider == "brave":
            return self.brave_api_key
        if self.search_provider == "serpapi":
            return self.serpapi_api_key
        return ""


def _parse_positive_int(raw_value: str | None, name: str, default: int, minimum: int = 1) -> int:
    """Parse and validate an integer environment setting."""
    if raw_value is None or raw_value.strip() == "":
        return default
    try:
        parsed = int(raw_value.strip())
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw_value!r}.") from exc
    if parsed < minimum:
        raise ConfigError(f"{name} must be at least {minimum}, got {parsed}.")
    return parsed


def load_settings(
    env_path: str | Path | None = None,
    *,
    load_env: bool = True,
    require_keys: bool = False,
    search_provider_override: str | None = None,
    max_sources_override: int | None = None,
) -> Settings:
    """Load settings from environment variables and optional .env file.

    Args:
        env_path: Optional explicit path to a .env file.
        load_env: Whether to read variables from a .env file before inspecting os.environ.
        require_keys: If True, raise ConfigError when required API keys are absent.
        search_provider_override: Optional CLI override for SEARCH_PROVIDER.
        max_sources_override: Optional CLI override for MAX_SOURCES.

    Returns:
        A validated Settings instance.

    Raises:
        ConfigError: If any setting has an invalid value or required API keys are missing.
    """
    if load_env:
        load_dotenv(dotenv_path=env_path, override=False)

    claude_model = os.getenv("CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL).strip()
    if not claude_model:
        claude_model = DEFAULT_CLAUDE_MODEL

    raw_provider = (
        search_provider_override
        if search_provider_override is not None
        else os.getenv("SEARCH_PROVIDER", DEFAULT_SEARCH_PROVIDER)
    )
    search_provider = raw_provider.strip().lower()
    if search_provider not in SUPPORTED_SEARCH_PROVIDERS:
        supported = ", ".join(SUPPORTED_SEARCH_PROVIDERS)
        raise ConfigError(
            f"Unsupported SEARCH_PROVIDER {raw_provider!r}. Choose one of: {supported}."
        )

    if max_sources_override is not None:
        if max_sources_override < 1:
            raise ConfigError(f"max_sources must be at least 1, got {max_sources_override}.")
        max_sources = max_sources_override
    else:
        max_sources = _parse_positive_int(
            os.getenv("MAX_SOURCES"), "MAX_SOURCES", DEFAULT_MAX_SOURCES, minimum=1
        )

    max_words_per_source = _parse_positive_int(
        os.getenv("MAX_WORDS_PER_SOURCE"),
        "MAX_WORDS_PER_SOURCE",
        DEFAULT_MAX_WORDS_PER_SOURCE,
        minimum=50,
    )

    raw_cache_dir = os.getenv("CACHE_DIR", DEFAULT_CACHE_DIR).strip() or DEFAULT_CACHE_DIR

    settings = Settings(
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
        claude_model=claude_model,
        search_provider=search_provider,
        brave_api_key=os.getenv("BRAVE_API_KEY", "").strip(),
        serpapi_api_key=os.getenv("SERPAPI_API_KEY", "").strip(),
        max_sources=max_sources,
        max_words_per_source=max_words_per_source,
        cache_dir=Path(raw_cache_dir),
    )

    if require_keys:
        validate_api_keys(settings)

    logger.debug(
        "Loaded settings: model=%s provider=%s max_sources=%d max_words=%d",
        settings.claude_model,
        settings.search_provider,
        settings.max_sources,
        settings.max_words_per_source,
    )
    return settings


def validate_api_keys(settings: Settings) -> None:
    """Ensure required API keys for the active configuration are present.

    Raises:
        ConfigError: With exact variable names and setup instructions if keys are missing.
    """
    missing: list[str] = []
    if not settings.anthropic_api_key:
        missing.append("ANTHROPIC_API_KEY")

    if settings.search_provider == "brave" and not settings.brave_api_key:
        missing.append("BRAVE_API_KEY")
    elif settings.search_provider == "serpapi" and not settings.serpapi_api_key:
        missing.append("SERPAPI_API_KEY")

    if missing:
        vars_formatted = ", ".join(missing)
        env_lines = "\n".join(f"  {var}=your_key_here" for var in missing)
        raise ConfigError(
            f"Missing required API key(s): {vars_formatted}.\n"
            f"Set them in a .env file in the project root (copy .env.example to .env) "
            f"or export them in your environment:\n{env_lines}"
        )
