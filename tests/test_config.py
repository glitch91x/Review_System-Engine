"""Unit tests for configuration loading and API key validation."""

from __future__ import annotations

import pytest

from review_agent.config import (
    DEFAULT_CLAUDE_MODEL,
    ConfigError,
    load_settings,
    validate_api_keys,
)


def test_load_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "ANTHROPIC_API_KEY",
        "CLAUDE_MODEL",
        "SEARCH_PROVIDER",
        "BRAVE_API_KEY",
        "SERPAPI_API_KEY",
        "MAX_SOURCES",
        "MAX_WORDS_PER_SOURCE",
        "CACHE_DIR",
    ):
        monkeypatch.delenv(var, raising=False)

    settings = load_settings(load_env=False)
    assert settings.claude_model == DEFAULT_CLAUDE_MODEL
    assert settings.search_provider == "brave"
    assert settings.max_sources == 5
    assert settings.max_words_per_source == 1500


def test_load_settings_rejects_invalid_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEARCH_PROVIDER", "bing")
    with pytest.raises(ConfigError, match="Unsupported SEARCH_PROVIDER"):
        load_settings(load_env=False)


def test_load_settings_rejects_non_int_max_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_SOURCES", "abc")
    with pytest.raises(ConfigError, match="MAX_SOURCES must be an integer"):
        load_settings(load_env=False)


def test_validate_api_keys_reports_exact_missing_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    settings = load_settings(load_env=False, search_provider_override="serpapi")

    with pytest.raises(ConfigError) as exc_info:
        validate_api_keys(settings)

    msg = str(exc_info.value)
    assert "ANTHROPIC_API_KEY" in msg
    assert "SERPAPI_API_KEY" in msg
