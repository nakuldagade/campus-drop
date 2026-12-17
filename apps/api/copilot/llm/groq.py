"""Groq over its OpenAI-compatible REST API: POST {base}/chat/completions (ADR 0019).

JSON mode is `response_format={"type": "json_object"}`; the schema itself is described in the
system prompt (JSON mode requires the word "JSON" in the messages). Bearer auth.
"""

from __future__ import annotations

import json
import time
from typing import Any

from copilot.llm.base import LLMBadOutput, LLMResult, Msg, maybe_json, post_json


class GroqProvider:
    name = "groq"

    def __init__(self, *, api_key: str, model: str, base_url: str, timeout: float) -> None:
        self._api_key = api_key
        self._model = model
        self._base = base_url.rstrip("/")
        self._timeout = timeout

    @property
    def url(self) -> str:
        return f"{self._base}/chat/completions"

    def build_body(
        self,
        messages: list[Msg],
        *,
        json_schema: dict[str, Any] | None,
        temperature: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        wire = [{"role": m.role, "content": m.content} for m in messages]
        body: dict[str, Any] = {
            "model": self._model,
            "messages": wire,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_schema is not None:
            body["response_format"] = {"type": "json_object"}
            schema_note = (
                "Respond with one JSON object only, matching this JSON Schema:\n"
                + json.dumps(json_schema, separators=(",", ":"))
            )
            wire.insert(0, {"role": "system", "content": schema_note})
        return body

    async def complete(
        self,
        messages: list[Msg],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> LLMResult:
        body = self.build_body(
            messages, json_schema=json_schema, temperature=temperature, max_tokens=max_tokens
        )
        start = time.monotonic()
        data = await post_json(
            self.url,
            headers={
                "authorization": f"Bearer {self._api_key}",
                "content-type": "application/json",
            },
            body=body,
            timeout_s=self._timeout,
        )
        latency_ms = int((time.monotonic() - start) * 1000)
        text = _text(data)
        raw_usage = data.get("usage")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        return LLMResult(
            text=text,
            json=maybe_json(text) if json_schema is not None else None,
            provider=self.name,
            latency_ms=latency_ms,
            input_tokens=_int(usage.get("prompt_tokens")),
            output_tokens=_int(usage.get("completion_tokens")),
        )


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _text(data: dict[str, Any]) -> str:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise LLMBadOutput("no_choices")
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise LLMBadOutput("empty_text")
    return content
