"""Ollama provider: free, local models via http://localhost:11434."""

from __future__ import annotations

import json
from collections.abc import Iterator

import httpx

from evidencehub.llm.base import LLMError, LLMRequest


class OllamaProvider:
    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def is_available(self) -> bool:
        try:
            resp = httpx.get(f"{self.base_url}/api/tags", timeout=1.5)
            resp.raise_for_status()
            names = {m.get("name", "") for m in resp.json().get("models", [])}
            return self.model in names or f"{self.model}:latest" in names
        except (httpx.HTTPError, ValueError):
            return False

    def stream(self, request: LLMRequest) -> Iterator[str]:
        payload = {
            "model": self.model,
            "stream": True,
            "messages": [{"role": "system", "content": request.system}, *request.messages],
            "options": {"temperature": request.temperature, "num_predict": request.max_tokens},
        }
        try:
            with httpx.stream(
                "POST", f"{self.base_url}/api/chat", json=payload, timeout=self.timeout
            ) as resp:
                if resp.status_code == 404:
                    raise LLMError(
                        f"Ollama model '{self.model}' is not installed. "
                        f"Run: ollama pull {self.model}"
                    )
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    if data.get("error"):
                        raise LLMError(f"Ollama error: {data['error']}")
                    delta = data.get("message", {}).get("content", "")
                    if delta:
                        yield delta
                    if data.get("done"):
                        break
        except httpx.HTTPError as exc:
            raise LLMError(f"Could not reach Ollama at {self.base_url}: {exc}") from exc
