"""Unit tests for page fetching and trafilatura text extraction."""

from __future__ import annotations

from unittest.mock import MagicMock

import requests

from review_agent.extract import extract_text, trim_to_words
from review_agent.fetch import fetch_page


def test_fetch_page_retries_transient_error_then_succeeds() -> None:
    ok_resp = MagicMock()
    ok_resp.status_code = 200
    ok_resp.headers = {"Content-Type": "text/html; charset=utf-8"}
    ok_resp.text = "<html><body><p>Review body</p></body></html>"

    session = MagicMock()
    session.get.side_effect = [requests.Timeout("slow"), ok_resp]

    res = fetch_page(
        "https://example.com/review",
        max_retries=2,
        backoff_seconds=0.0,
        session=session,
    )
    assert res.ok
    assert res.status_code == 200
    assert session.get.call_count == 2


def test_fetch_page_skips_blocked_403_without_retry() -> None:
    blocked_resp = MagicMock()
    blocked_resp.status_code = 403
    blocked_resp.headers = {"Content-Type": "text/html"}
    blocked_resp.text = "Forbidden"

    session = MagicMock()
    session.get.return_value = blocked_resp

    res = fetch_page(
        "https://paywall.example/review",
        max_retries=2,
        backoff_seconds=0.0,
        session=session,
    )
    assert not res.ok
    assert res.status_code == 403
    assert "blocked" in (res.error or "").lower()
    assert session.get.call_count == 1


def test_fetch_page_rejects_non_html_content() -> None:
    pdf_resp = MagicMock()
    pdf_resp.status_code = 200
    pdf_resp.headers = {"Content-Type": "application/pdf"}
    pdf_resp.text = "%PDF-1.4"

    session = MagicMock()
    session.get.return_value = pdf_resp

    res = fetch_page("https://example.com/manual.pdf", session=session)
    assert not res.ok
    assert "Unsupported content type" in (res.error or "")


def test_extract_text_trims_to_max_words() -> None:
    body_words = " ".join(f"word{i}" for i in range(120))
    html = f"<html><body><article><h1>Headphone Review</h1><p>{body_words}</p></article></body></html>"

    res = extract_text(html, url="https://example.com/review", max_words=60, min_words=20)
    assert res.ok
    assert res.word_count == 60
    assert res.truncated is True
    assert len((res.text or "").split()) == 60


def test_extract_text_rejects_too_little_text() -> None:
    html = "<html><body><article><p>Subscribe to read more.</p></article></body></html>"
    res = extract_text(html, min_words=30)
    assert not res.ok
    assert "Too little readable text" in (res.error or "") or "No readable text" in (res.error or "")


def test_trim_to_words_preserves_short_text() -> None:
    cleaned, count, truncated = trim_to_words("one   two\nthree", max_words=10)
    assert cleaned == "one two three"
    assert count == 3
    assert truncated is False
