"""Claude LLM client wrapper with Pydantic JSON validation and repair retries."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

JSON_FENCE_PATTERN = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


class LLMError(Exception):
    """Raised when Claude API calls fail or return invalid structured output."""


def _extract_json_text(raw_text: str) -> str:
    """Strip markdown fences or surrounding prose to isolate a JSON object/array."""
    text = raw_text.strip()
    fence_match = JSON_FENCE_PATTERN.search(text)
    if fence_match:
        text = fence_match.group(1).strip()

    if text.startswith("{") or text.startswith("["):
        return text

    start_obj = text.find("{")
    end_obj = text.rfind("}")
    if start_obj != -1 and end_obj != -1 and end_obj > start_obj:
        return text[start_obj : end_obj + 1]

    return text


def _collect_response_text(response: Any) -> str:
    """Extract concatenated text blocks from an Anthropic Messages response."""
    blocks = getattr(response, "content", None) or []
    parts: list[str] = []
    for block in blocks:
        block_type = getattr(block, "type", None)
        if block_type == "text" or (block_type is None and hasattr(block, "text")):
            text = getattr(block, "text", "")
            if text:
                parts.append(str(text))
    return "\n".join(parts).strip()


class ClaudeClient:
    """Wrapper around anthropic.Anthropic that guarantees schema-validated JSON output."""

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        max_tokens: int = 2048,
        client: Any | None = None,
    ) -> None:
        """Initialize the Claude client wrapper.

        Args:
            api_key: Anthropic API key.
            model: Claude model identifier (e.g. 'claude-sonnet-5-5').
            max_tokens: Default max output tokens per completion.
            client: Optional pre-configured Anthropic client (useful for tests).
        """
        if client is None and (not api_key or not api_key.strip()):
            raise LLMError(
                "Missing ANTHROPIC_API_KEY. Set ANTHROPIC_API_KEY in your .env file or environment."
            )
        self._model = model
        self._max_tokens = max_tokens
        self._client = client if client is not None else anthropic.Anthropic(api_key=api_key.strip())

    @property
    def model(self) -> str:
        """Return the configured Claude model ID."""
        return self._model

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        *,
        max_retries: int = 2,
        temperature: float = 0.0,
    ) -> T:
        """Request JSON from Claude and validate it against a Pydantic schema.

        On invalid JSON or schema validation failure, sends the validation error back
        to Claude and retries up to max_retries times.

        Args:
            system_prompt: System instructions guiding the task.
            user_prompt: Task input for the model.
            schema: Pydantic model class to validate the response against.
            max_retries: Number of repair retries after an initial invalid response.
            temperature: Sampling temperature.

        Returns:
            An instance of schema populated from the model's JSON response.

        Raises:
            LLMError: On API failures or if valid JSON cannot be obtained after retries.
        """
        schema_json = json.dumps(schema.model_json_schema(), indent=2)
        full_system = (
            f"{system_prompt.strip()}\n\n"
            "Respond with ONLY a single valid JSON object matching this JSON Schema "
            "(no markdown fences, no commentary):\n"
            f"{schema_json}"
        )

        messages: list[dict[str, str]] = [{"role": "user", "content": user_prompt}]
        attempts = max(1, max_retries + 1)
        last_error = "Unknown JSON validation error"

        for attempt in range(1, attempts + 1):
            logger.debug("Calling Claude model=%s (attempt %d/%d)", self._model, attempt, attempts)
            try:
                response = self._client.messages.create(
                    model=self._model,
                    max_tokens=self._max_tokens,
                    temperature=temperature,
                    system=full_system,
                    messages=messages,
                )
            except anthropic.AuthenticationError as exc:
                raise LLMError(
                    "Anthropic API authentication failed. Check ANTHROPIC_API_KEY in your .env file."
                ) from exc
            except anthropic.RateLimitError as exc:
                raise LLMError(
                    "Anthropic API rate limit exceeded. Please wait and try again."
                ) from exc
            except anthropic.AnthropicError as exc:
                raise LLMError(f"Anthropic API request failed: {exc}") from exc

            raw_text = _collect_response_text(response)
            candidate_json = _extract_json_text(raw_text)

            try:
                return schema.model_validate_json(candidate_json)
            except (ValidationError, ValueError) as exc:
                last_error = str(exc)
                logger.warning(
                    "Invalid JSON/schema from Claude (attempt %d/%d): %s",
                    attempt,
                    attempts,
                    last_error,
                )
                if attempt < attempts:
                    messages.append({"role": "assistant", "content": raw_text or "{}"})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Your previous output did not validate against the required JSON Schema.\n"
                                f"Validation error:\n{last_error}\n\n"
                                "Return ONLY a corrected JSON object matching the schema."
                            ),
                        }
                    )

        raise LLMError(
            f"Claude returned invalid JSON for {schema.__name__} after {attempts} attempts: {last_error}"
        )
