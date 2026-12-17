"""Gemini over REST: POST {base}/v1beta/models/{model}:generateContent (ADR 0019).

Shape (Google AI for Developers, generateContent): `systemInstruction`, `contents[]` with roles
`user`/`model`, `generationConfig` with `responseMimeType` and `responseSchema` (an OpenAPI
subset: uppercase types, no additionalProperties). The key travels in `x-goog-api-key`.
"""

from __future__ import annotations

import time
from typing import Any

from copilot.llm.base import LLMBadOutput, LLMResult, Msg, maybe_json, post_json

_SCHEMA_KEYS = frozenset(
    {
        "type",
        "enum",
        "properties",
        "required",
        "items",
        "description",
        "nullable",
        "minimum",
        "maximum",
        "minItems",
        "maxItems",
        "format",
    }
)


def to_gemini_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """JSON Schema → Gemini responseSchema subset."""
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key not in _SCHEMA_KEYS:
            continue
        if key == "type" and isinstance(value, str):
            out[key] = value.upper()
        elif key == "properties" and isinstance(value, dict):
            out[key] = {k: to_gemini_schema(v) for k, v in value.items()}
        elif key == "items" and isinstance(value, dict):
            out[key] = to_gemini_schema(value)
        else:
            out[key] = value
    return out


class GeminiProvider:
    name = "gemini"

    def __init__(self, *, api_key: str, model: str, base_url: str, timeout: float) -> None:
        self._api_key = api_key
        self._model = model
        self._base = base_url.rstrip("/")
        self._timeout = timeout

    @property
    def url(self) -> str:
        return f"{self._base}/v1beta/models/{self._model}:generateContent"

    def build_body(
        self,
        messages: list[Msg],
        *,
        json_schema: dict[str, Any] | None,
        temperature: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        contents = [
            {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
            for m in messages
            if m.role != "system"
        ]
        config: dict[str, Any] = {"temperature": temperature, "maxOutputTokens": max_tokens}
        if json_schema is not None:
            config["responseMimeType"] = "application/json"
            config["responseSchema"] = to_gemini_schema(json_schema)
        body: dict[str, Any] = {"contents": contents, "generationConfig": config}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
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
            headers={"x-goog-api-key": self._api_key, "content-type": "application/json"},
            body=body,
            timeout_s=self._timeout,
        )
        latency_ms = int((time.monotonic() - start) * 1000)
        text = _text(data)
        raw_usage = data.get("usageMetadata")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        return LLMResult(
            text=text,
            json=maybe_json(text) if json_schema is not None else None,
            provider=self.name,
            latency_ms=latency_ms,
            input_tokens=_int(usage.get("promptTokenCount")),
            output_tokens=_int(usage.get("candidatesTokenCount")),
        )


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _text(data: dict[str, Any]) -> str:
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise LLMBadOutput("no_candidates")
    content = candidates[0].get("content") if isinstance(candidates[0], dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        raise LLMBadOutput("no_parts")
    text = "".join(
        p["text"] for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)
    )
    if not text.strip():
        raise LLMBadOutput("empty_text")
    return text
