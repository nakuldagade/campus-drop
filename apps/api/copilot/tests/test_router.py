"""LLM providers over httpx (respx) and the router's fallback, repair and metrics."""

from __future__ import annotations

import json

import httpx
import pytest
import respx
import structlog
from pydantic import BaseModel

from copilot.errors import CopilotUnavailable
from copilot.llm.base import LLMBadOutput, LLMRateLimited, LLMUnavailable, Msg, maybe_json
from copilot.llm.gemini import GeminiProvider, to_gemini_schema
from copilot.llm.groq import GroqProvider
from copilot.llm.outputs import Explanation
from copilot.llm.router import CallMetric, LLMRouter, build_providers, build_router
from copilot.tests.fakes import ScriptedProvider

GEMINI_BASE = "https://gemini.test"
GROQ_BASE = "https://groq.test/openai/v1"
GEMINI_URL = f"{GEMINI_BASE}/v1beta/models/gem-model:generateContent"
GROQ_URL = f"{GROQ_BASE}/chat/completions"
MSGS = [Msg("system", "TASK: explain"), Msg("user", "hi")]


def gemini_body(text: str) -> dict:
    return {
        "candidates": [{"content": {"parts": [{"text": text}], "role": "model"}}],
        "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 7},
    }


def groq_body(text: str) -> dict:
    return {
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 7},
    }


def gemini() -> GeminiProvider:
    return GeminiProvider(api_key="g-key", model="gem-model", base_url=GEMINI_BASE, timeout=10)


def groq() -> GroqProvider:
    return GroqProvider(api_key="q-key", model="groq-model", base_url=GROQ_BASE, timeout=10)


@respx.mock
async def test_gemini_request_shape_and_result() -> None:
    route = respx.post(GEMINI_URL).mock(
        return_value=httpx.Response(200, json=gemini_body('{"text": "Hello"}'))
    )
    result = await gemini().complete(MSGS, json_schema=Explanation.model_json_schema())
    sent = json.loads(route.calls.last.request.content)
    assert route.calls.last.request.headers["x-goog-api-key"] == "g-key"
    assert sent["systemInstruction"]["parts"][0]["text"] == "TASK: explain"
    assert sent["contents"] == [{"role": "user", "parts": [{"text": "hi"}]}]
    cfg = sent["generationConfig"]
    assert cfg["responseMimeType"] == "application/json"
    assert cfg["responseSchema"]["type"] == "OBJECT"
    assert "additionalProperties" not in json.dumps(cfg["responseSchema"])
    assert result.json == {"text": "Hello"}
    assert (result.provider, result.input_tokens, result.output_tokens) == ("gemini", 12, 7)


@respx.mock
async def test_groq_request_shape_and_result() -> None:
    route = respx.post(GROQ_URL).mock(
        return_value=httpx.Response(200, json=groq_body('{"text": "Hi"}'))
    )
    result = await groq().complete([*MSGS, Msg("assistant", "x")], json_schema={"type": "object"})
    req = route.calls.last.request
    sent = json.loads(req.content)
    assert req.headers["authorization"] == "Bearer q-key"
    assert sent["model"] == "groq-model"
    assert sent["response_format"] == {"type": "json_object"}
    assert "JSON" in sent["messages"][0]["content"]
    assert [m["role"] for m in sent["messages"]] == ["system", "system", "user", "assistant"]
    assert result.json == {"text": "Hi"}


@respx.mock
@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx.Response(429), LLMRateLimited),
        (httpx.Response(503), LLMUnavailable),
        (httpx.Response(401), LLMUnavailable),
        (httpx.Response(200, text="not json"), LLMBadOutput),
        (httpx.Response(200, json=[1]), LLMBadOutput),
        (httpx.Response(200, json={"candidates": []}), LLMBadOutput),
        (httpx.Response(200, json={"candidates": [{"content": {}}]}), LLMBadOutput),
        (httpx.Response(200, json=gemini_body("  ")), LLMBadOutput),
    ],
)
async def test_gemini_error_mapping(response: httpx.Response, error: type[Exception]) -> None:
    respx.post(GEMINI_URL).mock(return_value=response)
    with pytest.raises(error):
        await gemini().complete(MSGS)


@respx.mock
@pytest.mark.parametrize(
    ("side_effect", "reason"),
    [(httpx.ReadTimeout("slow"), "timeout"), (httpx.ConnectError("down"), "transport")],
)
async def test_timeouts_and_transport_errors(side_effect: Exception, reason: str) -> None:
    respx.post(GROQ_URL).mock(side_effect=side_effect)
    with pytest.raises(LLMUnavailable, match=reason):
        await groq().complete(MSGS)


@respx.mock
async def test_groq_empty_reply_is_bad_output() -> None:
    respx.post(GROQ_URL).mock(return_value=httpx.Response(200, json={"choices": []}))
    with pytest.raises(LLMBadOutput):
        await groq().complete(MSGS)
    respx.post(GROQ_URL).mock(return_value=httpx.Response(200, json=groq_body("")))
    with pytest.raises(LLMBadOutput):
        await groq().complete(MSGS)


@respx.mock
async def test_router_falls_back_from_gemini_429_to_groq() -> None:
    respx.post(GEMINI_URL).mock(return_value=httpx.Response(429))
    respx.post(GROQ_URL).mock(return_value=httpx.Response(200, json=groq_body('{"text": "ok"}')))
    metrics: list[CallMetric] = []

    async def hook(m: CallMetric) -> None:
        metrics.append(m)

    out, provider = await LLMRouter([gemini(), groq()], on_call=hook).complete_model(
        MSGS, Explanation, node="explain"
    )
    assert (out.text, provider) == ("ok", "groq")
    assert [(m.provider, m.status) for m in metrics] == [("gemini", "error"), ("groq", "ok")]
    assert metrics[0].error_class.startswith("LLMRateLimited")


@respx.mock
async def test_both_down_raises_copilot_unavailable() -> None:
    respx.post(GEMINI_URL).mock(return_value=httpx.Response(429))
    respx.post(GROQ_URL).mock(return_value=httpx.Response(500))
    with pytest.raises(CopilotUnavailable) as exc:
        await LLMRouter([gemini(), groq()]).complete_model(MSGS, Explanation, node="explain")
    assert exc.value.extra == {"fallback": "use_form"}
    assert exc.value.status == 503


async def test_no_providers_is_unavailable() -> None:
    router = LLMRouter([])
    assert not router.available
    with pytest.raises(CopilotUnavailable):
        await router.complete_model(MSGS, Explanation, node="explain")


async def test_bad_output_gets_one_repair_on_the_same_provider() -> None:
    first = ScriptedProvider("gemini", ["not json", {"text": "fixed"}])
    out, provider = await LLMRouter([first]).complete_model(MSGS, Explanation, node="explain")
    assert (out.text, provider) == ("fixed", "gemini")
    repair = first.calls[1][-1].content
    assert "JSON" in repair
    assert "not json" not in repair  # the summary never echoes content


async def test_invalid_twice_moves_to_next_provider() -> None:
    first = ScriptedProvider("gemini", [{"text": ""}, {"wrong": 1}])
    second = ScriptedProvider("groq", [{"text": "from groq"}])
    out, provider = await LLMRouter([first, second]).complete_model(
        MSGS, Explanation, node="explain"
    )
    assert (out.text, provider) == ("from groq", "groq")
    assert "text: string_too_short" in first.calls[1][-1].content


async def test_metric_hook_failure_never_breaks_a_call() -> None:
    async def broken(_m: CallMetric) -> None:
        raise RuntimeError("db down")

    router = LLMRouter([ScriptedProvider("gemini", [{"text": "ok"}])], on_call=broken)
    out, _ = await router.complete_model(MSGS, Explanation, node="explain")
    assert out.text == "ok"


async def test_logs_carry_no_content() -> None:
    secret = "SECRET-MENU-TEXT"
    with structlog.testing.capture_logs() as logs:
        await LLMRouter([ScriptedProvider("gemini", [{"text": secret}])]).complete_model(
            [Msg("user", secret)], Explanation, node="explain"
        )
    assert logs and secret not in json.dumps(logs, default=str)
    assert logs[0]["event"] == "llm.call"
    assert {"provider", "node", "latency_ms", "usage_in", "usage_out"} <= set(logs[0])


def test_build_providers_reads_env_order_and_skips_missing_keys(settings) -> None:
    settings.LLM_PROVIDER_ORDER = "groq,gemini"
    settings.GROQ_API_KEY, settings.GROQ_MODEL = "k", "groq-model-from-env"
    assert [p.name for p in build_providers()] == ["groq"]
    settings.GEMINI_API_KEY, settings.GEMINI_MODEL = "k2", "gem-from-env"
    providers = build_providers()
    assert [p.name for p in providers] == ["groq", "gemini"]
    assert isinstance(providers[1], GeminiProvider)
    assert "gem-from-env" in providers[1].url
    assert build_router("hash").available


def test_schema_and_json_helpers() -> None:
    schema = to_gemini_schema(
        {
            "type": "object",
            "additionalProperties": False,
            "title": "X",
            "properties": {"a": {"type": "array", "items": {"type": "integer"}}},
        }
    )
    assert schema == {
        "type": "OBJECT",
        "properties": {"a": {"type": "ARRAY", "items": {"type": "INTEGER"}}},
    }
    assert maybe_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert maybe_json("nope") is None


class _Two(BaseModel):
    a: int


# ---- provider health, read by /readyz ---------------------------------------------------------


async def test_router_records_provider_outcomes_for_readyz() -> None:
    from core.services import provider_health

    broken = ScriptedProvider("gemini", [LLMUnavailable("http_404")])
    working = ScriptedProvider("groq", [{"text": "ok"}])
    router = LLMRouter([broken, working])
    await router.complete_model(MSGS, Explanation, node="explain")
    bad = provider_health.last("gemini")
    good = provider_health.last("groq")
    assert bad is not None and (bad.status, bad.reason) == ("error", "http_404")
    assert good is not None and (good.status, good.reason) == ("ok", None)
