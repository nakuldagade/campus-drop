"""LLMRouter: providers in LLM_PROVIDER_ORDER with fallback (ADR 0019).

- On 429, 5xx, timeout or transport failure: move to the next provider.
- On output that does not validate: one repair attempt on the same provider (the validation error
  summary, never the content, is appended), then the next provider.
- When every provider has failed, or none is configured: CopilotUnavailable.
- Metrics carry provider, node, latency, token counts, status and error class. Never content.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

import structlog
from asgiref.sync import sync_to_async
from pydantic import BaseModel, ValidationError

from copilot import conf
from copilot.errors import CopilotUnavailable
from copilot.llm.base import LLMError, LLMProvider, LLMResult, Msg
from copilot.llm.gemini import GeminiProvider
from copilot.llm.groq import GroqProvider
from core.models import AuditStatus
from core.services import provider_health
from core.services.audit import record

logger = structlog.get_logger("copilot.llm")
M = TypeVar("M", bound=BaseModel)


@dataclass(frozen=True)
class CallMetric:
    provider: str
    node: str
    status: str  # "ok" | "error"
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    error_class: str = ""


MetricHook = Callable[[CallMetric], Awaitable[None]]


def _validation_summary(exc: ValidationError | None) -> str:
    if exc is None:
        return "The reply was not a JSON object."
    parts = [
        f"{'.'.join(str(p) for p in err['loc']) or '(root)'}: {err['type']}"
        for err in exc.errors(include_input=False, include_url=False)[:8]
    ]
    return "Fix these fields: " + "; ".join(parts)


class LLMRouter:
    def __init__(self, providers: Sequence[LLMProvider], *, on_call: MetricHook | None = None):
        self.providers = list(providers)
        self._on_call = on_call

    @property
    def available(self) -> bool:
        return bool(self.providers)

    async def _metric(self, metric: CallMetric) -> None:
        log = logger.info if metric.status == "ok" else logger.warning
        log(
            "llm.call",
            provider=metric.provider,
            node=metric.node,
            status=metric.status,
            latency_ms=metric.latency_ms,
            # Token counts as usage_in/usage_out: core.logging redacts any key containing "token".
            usage_in=metric.input_tokens,
            usage_out=metric.output_tokens,
            error_class=metric.error_class or None,
        )
        if self._on_call is not None:
            try:
                await self._on_call(metric)
            except Exception as exc:  # metrics never break a request
                logger.warning("llm.metric_failed", error_class=type(exc).__name__)

    async def _call(
        self,
        provider: LLMProvider,
        messages: list[Msg],
        *,
        node: str,
        schema: dict[str, Any],
        temperature: float,
        max_tokens: int,
    ) -> LLMResult:
        start = time.monotonic()
        try:
            result = await provider.complete(
                messages, json_schema=schema, temperature=temperature, max_tokens=max_tokens
            )
        except LLMError as exc:
            provider_health.record(provider.name, ok=False, reason=str(exc))
            await self._metric(
                CallMetric(
                    provider=provider.name,
                    node=node,
                    status="error",
                    latency_ms=int((time.monotonic() - start) * 1000),
                    error_class=f"{type(exc).__name__}:{exc}"[:64],
                )
            )
            raise
        provider_health.record(provider.name, ok=True)
        await self._metric(
            CallMetric(
                provider=provider.name,
                node=node,
                status="ok",
                latency_ms=result.latency_ms,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
            )
        )
        return result

    async def complete_model(
        self,
        messages: list[Msg],
        output: type[M],
        *,
        node: str,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> tuple[M, str]:
        """Validated structured output and the name of the provider that produced it."""
        schema = output.model_json_schema()
        for provider in self.providers:
            convo = list(messages)
            for attempt in range(2):  # first try + one repair
                try:
                    result = await self._call(
                        provider,
                        convo,
                        node=node,
                        schema=schema,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                except LLMError:  # 429, 5xx, timeout, transport or an empty reply
                    break
                error: ValidationError | None = None
                if isinstance(result.json, dict):
                    try:
                        return output.model_validate(result.json), provider.name
                    except ValidationError as exc:
                        error = exc
                logger.warning("llm.bad_output", provider=provider.name, node=node, attempt=attempt)
                convo = [
                    *messages,
                    Msg("assistant", result.text[:2000]),
                    Msg(
                        "user",
                        _validation_summary(error)
                        + " Reply again with only one JSON object that matches the schema.",
                    ),
                ]
        raise CopilotUnavailable()


async def audit_metric(metric: CallMetric, *, hashed_user: str) -> None:
    """AuditEvent(event="llm.call", server=provider, tool=node). Token counts stay in logs."""
    await sync_to_async(record)(
        "llm.call",
        status=AuditStatus.OK if metric.status == "ok" else AuditStatus.ERROR,
        hashed_user=hashed_user,
        server=metric.provider[:16],
        tool=metric.node[:64],
        error_class=metric.error_class,
        duration_ms=metric.latency_ms,
    )


def build_providers() -> list[LLMProvider]:
    """Providers in LLM_PROVIDER_ORDER. A missing key or model disables that provider."""
    cfg = conf.llm()
    providers: list[LLMProvider] = []
    for name in cfg.order:
        pc = cfg.providers.get(name)
        if pc is None or not pc.api_key or not pc.model:
            continue
        cls = GeminiProvider if name == "gemini" else GroqProvider
        providers.append(
            cls(
                api_key=pc.api_key,
                model=pc.model,
                base_url=pc.base_url,
                timeout=cfg.timeout_seconds,
            )
        )
    return providers


def build_router(hashed_user: str | None = None) -> LLMRouter:
    hook: MetricHook | None = None
    if hashed_user is not None:
        user_hash = hashed_user

        async def hook(metric: CallMetric) -> None:
            await audit_metric(metric, hashed_user=user_hash)

    return LLMRouter(build_providers(), on_call=hook)
