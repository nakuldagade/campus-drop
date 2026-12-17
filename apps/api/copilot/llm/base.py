"""LLM provider interface (ADR 0019). Providers are plain httpx clients; no vendor SDKs.

Providers never retry and never log content. They raise:
- LLMRateLimited on HTTP 429;
- LLMUnavailable on 5xx, timeouts, transport errors and other non-2xx responses;
- LLMBadOutput when the response has no usable text.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class Msg:
    role: Role
    content: str


@dataclass(frozen=True)
class LLMResult:
    text: str
    json: Any | None
    provider: str
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMError(Exception):
    """Base for provider failures. `str(exc)` is a fixed reason code, never content."""


class LLMRateLimited(LLMError):
    pass


class LLMUnavailable(LLMError):
    pass


class LLMBadOutput(LLMError):
    pass


class LLMProvider(Protocol):
    name: str

    async def complete(
        self,
        messages: list[Msg],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> LLMResult: ...


def raise_for_status(response: httpx.Response) -> None:
    if response.status_code == 429:
        raise LLMRateLimited("http_429")
    if response.status_code >= 500:
        raise LLMUnavailable(f"http_{response.status_code}")
    if response.status_code >= 400:
        # Bad key, unknown model or a rejected request: this provider cannot serve us now.
        raise LLMUnavailable(f"http_{response.status_code}")


async def post_json(
    url: str, *, headers: dict[str, str], body: dict[str, Any], timeout_s: float
) -> dict[str, Any]:
    """One POST with one AsyncClient per call. Maps transport failures to LLMUnavailable."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout_s)) as client:
            response = await client.post(url, headers=headers, json=body)
    except httpx.TimeoutException:
        raise LLMUnavailable("timeout") from None
    except httpx.HTTPError:
        raise LLMUnavailable("transport") from None
    raise_for_status(response)
    try:
        data = response.json()
    except ValueError:
        raise LLMBadOutput("non_json_body") from None
    if not isinstance(data, dict):
        raise LLMBadOutput("non_object_body")
    return data


def maybe_json(text: str) -> Any | None:
    """Parse model text as JSON, tolerating a ```json fence. None when it is not JSON."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.lower().startswith("json"):
            stripped = stripped[4:]
    try:
        return json.loads(stripped)
    except ValueError:
        return None
