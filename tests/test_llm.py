"""Unit tests for the ClaudeClient JSON wrapper and repair retries."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel

from review_agent.llm import ClaudeClient, LLMError


class _DummyModel(BaseModel):
    name: str
    rating: int


def _fake_message(text: str) -> SimpleNamespace:
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)])


def test_complete_json_strips_fences_and_validates() -> None:
    mock_sdk = MagicMock()
    mock_sdk.messages.create.return_value = _fake_message(
        '```json\n{"name": "Sony WH-1000XM5", "rating": 9}\n```'
    )
    client = ClaudeClient(api_key="test", model="claude-sonnet-5-5", client=mock_sdk)

    result = client.complete_json("system", "user", _DummyModel)
    assert result.name == "Sony WH-1000XM5"
    assert result.rating == 9


def test_complete_json_retries_on_bad_json_and_recovers() -> None:
    mock_sdk = MagicMock()
    mock_sdk.messages.create.side_effect = [
        _fake_message("not valid json at all"),
        _fake_message('{"name": "Sony WH-1000XM5", "rating": 8}'),
    ]
    client = ClaudeClient(api_key="test", model="claude-sonnet-5-5", client=mock_sdk)

    result = client.complete_json("system", "user", _DummyModel, max_retries=2)
    assert result.rating == 8
    assert mock_sdk.messages.create.call_count == 2


def test_complete_json_raises_after_exhausting_retries() -> None:
    mock_sdk = MagicMock()
    mock_sdk.messages.create.return_value = _fake_message('{"name": "missing rating"}')
    client = ClaudeClient(api_key="test", model="claude-sonnet-5-5", client=mock_sdk)

    with pytest.raises(LLMError, match="invalid JSON"):
        client.complete_json("system", "user", _DummyModel, max_retries=1)
    assert mock_sdk.messages.create.call_count == 2
