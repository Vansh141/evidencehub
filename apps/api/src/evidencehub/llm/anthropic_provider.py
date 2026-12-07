"""Anthropic provider (optional): set ANTHROPIC_API_KEY and LLM_PROVIDER=anthropic|auto."""

from __future__ import annotations

from collections.abc import Iterator

import anthropic

from evidencehub.llm.base import LLMError, LLMRequest


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, model: str, timeout: float = 120.0) -> None:
        self.model = model
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=2)

    def stream(self, request: LLMRequest) -> Iterator[str]:
        try:
            with self._client.messages.stream(
                model=self.model,
                max_tokens=request.max_tokens,
                system=request.system,
                messages=request.messages,  # type: ignore[arg-type]
            ) as stream:
                yield from stream.text_stream
        except anthropic.APIError as exc:
            raise LLMError(f"Anthropic API error: {exc.__class__.__name__}") from exc
