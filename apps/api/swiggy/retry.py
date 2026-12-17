"""Retry policy (ADR 0006): pure decisions plus an async runner with injected clock/sleep/rng.

- At most 4 attempts and a 30 s wall-clock budget that includes call time.
- Backoff before retry k: 500 ms * 2^(k-1) * uniform(0.7, 1.3).
- 429 / -32000: sleep Retry-After (default 30 s) instead of the backoff, never in addition.
- A retry is skipped when delay + the 10 s per-call timeout would not fit the remaining budget.
- Placement tools are retry_class="never": never auto-retried (check-then-retry lives in M1).
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol, TypeVar

from swiggy.errors import (
    SwiggyError,
    SwiggyRateLimited,
    SwiggyTimeout,
    SwiggyUpstreamError,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

RetryClass = Literal["safe", "never"]

MAX_ATTEMPTS = 4
BASE_DELAY_SECONDS = 0.5
JITTER = 0.3
BUDGET_SECONDS = 30.0
PER_CALL_TIMEOUT_SECONDS = 10.0

PLACEMENT_TOOLS = frozenset({"place_food_order", "checkout", "book_table", "place_event_order"})
SAFE_PREFIXES = ("get_", "search_", "discover_", "list_", "fetch_")
SAFE_TOOLS = frozenset(
    {
        "tools/list",
        "track_food_order",
        "check_payment_status",
        "update_food_cart",
        "flush_food_cart",
        "apply_food_coupon",
        # ADR 0016: confirm_order is idempotent (live); the cart creates are idempotent in
        # effect (a retry yields a fresh cartKey and charges nothing).
        "confirm_order",
        "create_cart",
        "create_event_cart",
    }
)

T = TypeVar("T")


async def async_sleep(seconds: float) -> None:
    """Default backoff sleep; tests monkeypatch this module attribute."""
    await asyncio.sleep(seconds)


class Rng(Protocol):
    def uniform(self, a: float, b: float) -> float: ...


def retry_class_for(tool: str) -> RetryClass:
    """Default class for a tool name. Unknown mutating tools default to "never"."""
    if tool in PLACEMENT_TOOLS:
        return "never"
    if tool in SAFE_TOOLS or tool.startswith(SAFE_PREFIXES):
        return "safe"
    return "never"


def backoff_delay(retry_number: int, rng: Rng) -> float:
    """Delay before retry `retry_number` (1-based)."""
    factor = float(rng.uniform(1 - JITTER, 1 + JITTER))
    return BASE_DELAY_SECONDS * float(2 ** (retry_number - 1)) * factor


@dataclass(frozen=True)
class Decision:
    retry: bool
    delay: float = 0.0
    budget_exhausted: bool = False


def decide(
    retry_class: RetryClass,
    error: SwiggyError,
    *,
    attempts_made: int,
    elapsed: float,
    rng: Rng,
) -> Decision:
    """Whether to retry after `attempts_made` attempts that took `elapsed` seconds in total."""
    if retry_class != "safe" or not error.retriable:
        return Decision(retry=False)
    if attempts_made >= MAX_ATTEMPTS:
        return Decision(retry=False)
    if isinstance(error, SwiggyRateLimited):
        delay = error.retry_after
    else:
        delay = backoff_delay(attempts_made, rng)
    if elapsed + delay + PER_CALL_TIMEOUT_SECONDS > BUDGET_SECONDS:
        return Decision(retry=False, budget_exhausted=True)
    return Decision(retry=True, delay=delay)


async def run_with_retry[T](
    attempt: Callable[[], Awaitable[T]],
    *,
    retry_class: RetryClass,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] | None = None,
    rng: Rng | None = None,
    on_retry: Callable[[SwiggyError, float], None] | None = None,
) -> T:
    """Run `attempt` under the policy. Each attempt is capped at the per-call timeout and at the
    remaining budget. Non-Swiggy exceptions propagate unchanged."""
    rng = rng or random.SystemRandom()
    start = clock()
    attempts = 0
    while True:
        attempts += 1
        remaining = BUDGET_SECONDS - (clock() - start)
        try:
            async with asyncio.timeout(min(PER_CALL_TIMEOUT_SECONDS, max(remaining, 0.001))):
                return await attempt()
        except TimeoutError:
            error: SwiggyError = SwiggyUpstreamError(timeout=True)
        except SwiggyError as exc:
            error = exc
        decision = decide(
            retry_class, error, attempts_made=attempts, elapsed=clock() - start, rng=rng
        )
        if not decision.retry:
            if decision.budget_exhausted and isinstance(error, SwiggyUpstreamError):
                raise SwiggyTimeout() from error
            if isinstance(error, SwiggyUpstreamError) and error.timeout:
                raise SwiggyTimeout() from error
            raise error
        if on_retry is not None:
            on_retry(error, decision.delay)
        await (sleep or async_sleep)(decision.delay)
