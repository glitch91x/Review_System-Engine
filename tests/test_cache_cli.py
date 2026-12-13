"""Unit tests for DiskCache and CLI argument handling."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from review_agent.cache import DiskCache
from review_agent.cli import main
from review_agent.schemas import CitedClaim, FinalReview, SourceReference


def test_disk_cache_round_trip_and_corruption_handling(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    cache.set("search", {"q": "xm5"}, [{"title": "Review"}])
    assert cache.get("search", {"q": "xm5"}) == [{"title": "Review"}]

    # Corrupt file should gracefully return None
    corrupt_path = cache.set("search", {"q": "corrupt"}, {"ok": True})
    assert corrupt_path is not None
    corrupt_path.write_text("{broken json", encoding="utf-8")
    assert cache.get("search", {"q": "corrupt"}) is None

    assert cache.clear() >= 1


def test_cli_missing_api_keys_prints_clear_error_without_traceback(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for var in ("ANTHROPIC_API_KEY", "BRAVE_API_KEY", "SERPAPI_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    with patch("review_agent.config.load_dotenv"):
        code = main(["Sony WH-1000XM5"])

    captured = capsys.readouterr()
    assert code == 1
    assert "ANTHROPIC_API_KEY" in captured.err
    assert "BRAVE_API_KEY" in captured.err
    assert "Traceback" not in captured.err


def test_cli_json_and_readable_output_with_flags(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-a")
    monkeypatch.setenv("BRAVE_API_KEY", "test-b")
    monkeypatch.setenv("SERPAPI_API_KEY", "test-s")

    fake_review = FinalReview(
        product_name="Sony WH-1000XM5",
        category="headphones",
        score=9.0,
        verdict_summary="Class-leading noise cancellation.",
        top_pros=[CitedClaim(claim="Great ANC", source_numbers=[1])],
        top_cons=[CitedClaim(claim="Bulky case", source_numbers=[1])],
        who_should_buy=[CitedClaim(claim="Travelers", source_numbers=[1])],
        who_should_skip=[CitedClaim(claim="Gym users", source_numbers=[1])],
        sources=[
            SourceReference(
                index=1,
                title="Tech Review",
                url="https://tech.example/xm5",
                sentiment="positive",
            )
        ],
    )

    with patch("review_agent.cli.run_review_pipeline", return_value=fake_review) as mock_run:
        code = main(["--provider", "serpapi", "--max-sources", "3", "--json", "Sony WH-1000XM5"])

    assert code == 0
    settings_passed = mock_run.call_args.args[1]
    assert settings_passed.search_provider == "serpapi"
    assert settings_passed.max_sources == 3
    out = capsys.readouterr().out
    assert '"score": 9.0' in out

    with patch("review_agent.cli.run_review_pipeline", return_value=fake_review):
        code_text = main(["Sony WH-1000XM5"])
    assert code_text == 0
    text_out = capsys.readouterr().out
    assert "Verdict Score: 9.0 / 10" in text_out
    assert "Great ANC [1]" in text_out
