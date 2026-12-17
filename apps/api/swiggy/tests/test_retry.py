"""Retry policy (ADR 0006): pure decisions, the runner with an injected clock, and properties."""

from __future__ import annotations

import asyncio
import contextlib

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from swiggy import retry
from swiggy.errors import (
    SwiggyClientError,
    SwiggyError,
    SwiggyRateLimited,
    SwiggyTimeout,
    SwiggyToolError,
    SwiggyUpstreamError,
)


class FixedRng:
    def __init__(self, value: float = 1.0) -> None:
        self.value = value

    def uniform(self, a: float, b: float) -> float:
        assert (a, b) == pytest.approx((0.7, 1.3))
        return self.value


class FakeClock:
    """Monotonic clock advanced only by the fake sleep (and explicit ticks)."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.mark.parametrize(
    ("tool", "cls"),
    [
        ("place_food_order", "never"),
        ("checkout", "never"),
        ("book_table", "never"),
        ("place_event_order", "never"),
        ("get_food_orders", "safe"),
        ("search_restaurants", "safe"),
        ("discover_events", "safe"),
        ("list_event_shows", "safe"),
        ("fetch_food_coupons", "safe"),
        ("track_food_order", "safe"),
        ("check_payment_status", "safe"),
        ("update_food_cart", "safe"),
        ("flush_food_cart", "safe"),
        ("apply_food_coupon", "safe"),
        ("tools/list", "safe"),
        ("create_address", "never"),
        ("confirm_order", "safe"),  # ADR 0016
        ("create_cart", "safe"),
        ("create_event_cart", "safe"),
        ("report_error", "never"),
    ],
)
def test_retry_class_for(tool: str, cls: str) -> None:
    assert retry.retry_class_for(tool) == cls


def test_backoff_schedule_with_jitter_bounds() -> None:
    assert [retry.backoff_delay(k, FixedRng()) for k in (1, 2, 3)] == [0.5, 1.0, 2.0]
    assert retry.backoff_delay(1, FixedRng(0.7)) == pytest.approx(0.35)
    assert retry.backoff_delay(3, FixedRng(1.3)) == pytest.approx(2.6)


def test_decide_never_class_and_terminal_errors() -> None:
    rng = FixedRng()
    up = SwiggyUpstreamError()
    assert not retry.decide("never", up, attempts_made=1, elapsed=0, rng=rng).retry
    for err in (SwiggyClientError(), SwiggyToolError("closed")):
        assert not retry.decide("safe", err, attempts_made=1, elapsed=0, rng=rng).retry


def test_decide_attempt_cap_and_budget() -> None:
    rng = FixedRng()
    up = SwiggyUpstreamError()
    assert retry.decide("safe", up, attempts_made=3, elapsed=0, rng=rng).retry
    assert not retry.decide("safe", up, attempts_made=4, elapsed=0, rng=rng).retry
    tight = retry.decide("safe", up, attempts_made=1, elapsed=19.6, rng=rng)
    assert not tight.retry
    assert tight.budget_exhausted


def test_rate_limit_uses_retry_after_instead_of_backoff() -> None:
    decision = retry.decide(
        "safe", SwiggyRateLimited(3), attempts_made=1, elapsed=0, rng=FixedRng()
    )
    assert decision == retry.Decision(retry=True, delay=3)
    default = retry.decide("safe", SwiggyRateLimited(), attempts_made=1, elapsed=0, rng=FixedRng())
    assert not default.retry  # 30 s + 10 s per-call timeout never fits the 30 s budget
    assert default.budget_exhausted


async def test_runner_retries_upstream_then_succeeds() -> None:
    clock = FakeClock()
    calls = 0

    async def attempt() -> str:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise SwiggyUpstreamError()
        return "ok"

    seen: list[float] = []
    result = await retry.run_with_retry(
        attempt,
        retry_class="safe",
        clock=clock,
        sleep=clock.sleep,
        rng=FixedRng(),
        on_retry=lambda _e, d: seen.append(d),
    )
    assert result == "ok"
    assert calls == 3
    assert clock.sleeps == seen == [0.5, 1.0]


async def test_runner_stops_after_four_attempts() -> None:
    clock = FakeClock()
    calls = 0

    async def attempt() -> None:
        nonlocal calls
        calls += 1
        raise SwiggyUpstreamError()

    with pytest.raises(SwiggyUpstreamError) as info:
        await retry.run_with_retry(
            attempt, retry_class="safe", clock=clock, sleep=clock.sleep, rng=FixedRng()
        )
    assert not isinstance(info.value, SwiggyTimeout)
    assert calls == 4
    assert clock.sleeps == [0.5, 1.0, 2.0]


async def test_runner_never_class_makes_exactly_one_attempt() -> None:
    clock = FakeClock()
    calls = 0

    async def attempt() -> None:
        nonlocal calls
        calls += 1
        raise SwiggyUpstreamError()

    with pytest.raises(SwiggyUpstreamError):
        await retry.run_with_retry(attempt, retry_class="never", clock=clock, sleep=clock.sleep)
    assert calls == 1
    assert clock.sleeps == []


async def test_runner_budget_exhaustion_becomes_timeout() -> None:
    clock = FakeClock()

    async def attempt() -> None:
        clock.now += 9.0  # each attempt is slow
        raise SwiggyUpstreamError()

    with pytest.raises(SwiggyTimeout):
        await retry.run_with_retry(
            attempt, retry_class="safe", clock=clock, sleep=clock.sleep, rng=FixedRng()
        )
    assert clock.now < retry.BUDGET_SECONDS


async def test_runner_rate_limited_does_not_fit_raises_rate_limited() -> None:
    clock = FakeClock()

    async def attempt() -> None:
        raise SwiggyRateLimited(30)

    with pytest.raises(SwiggyRateLimited):
        await retry.run_with_retry(attempt, retry_class="safe", clock=clock, sleep=clock.sleep)
    assert clock.sleeps == []


async def test_runner_per_call_timeout_maps_to_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(retry, "PER_CALL_TIMEOUT_SECONDS", 0.01)
    calls = 0

    async def attempt() -> None:
        nonlocal calls
        calls += 1
        await asyncio.sleep(1)

    with pytest.raises(SwiggyTimeout):
        await retry.run_with_retry(attempt, retry_class="never")
    assert calls == 1


async def test_runner_uses_patchable_default_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(retry, "async_sleep", fake_sleep)
    calls = 0

    async def attempt() -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise SwiggyRateLimited(2)
        return calls

    assert await retry.run_with_retry(attempt, retry_class="safe") == 2
    assert slept == [2]


async def test_real_default_sleep_is_asyncio_sleep() -> None:
    await retry.async_sleep(0)


async def test_non_swiggy_exceptions_propagate() -> None:
    async def attempt() -> None:
        raise KeyError("x")

    with pytest.raises(KeyError):
        await retry.run_with_retry(attempt, retry_class="safe")


errors = st.sampled_from(
    [
        SwiggyUpstreamError(),
        SwiggyRateLimited(1),
        SwiggyRateLimited(5),
        SwiggyRateLimited(30),
        SwiggyClientError(),
        SwiggyToolError("x"),
    ]
)


@settings(suppress_health_check=[HealthCheck.too_slow])  # shared, loaded CI box
@given(
    error=errors,
    retry_class=st.sampled_from(["safe", "never"]),
    attempts=st.integers(min_value=1, max_value=10),
    elapsed=st.floats(min_value=0, max_value=60),
    jitter=st.floats(min_value=0.7, max_value=1.3),
)
def test_property_decisions_respect_limits(
    error: SwiggyError, retry_class: str, attempts: int, elapsed: float, jitter: float
) -> None:
    decision = retry.decide(
        retry_class,  # type: ignore[arg-type]
        error,
        attempts_made=attempts,
        elapsed=elapsed,
        rng=FixedRng(jitter),
    )
    if decision.retry:
        assert retry_class == "safe"
        assert attempts < retry.MAX_ATTEMPTS
        assert error.retriable
        assert elapsed + decision.delay + retry.PER_CALL_TIMEOUT_SECONDS <= retry.BUDGET_SECONDS


@settings(suppress_health_check=[HealthCheck.too_slow])  # shared, loaded CI box
@given(
    failures=st.lists(errors, min_size=1, max_size=8),
    cost=st.floats(min_value=0, max_value=12),
    jitter=st.floats(min_value=0.7, max_value=1.3),
)
def test_property_runner_never_exceeds_attempts_or_budget(
    failures: list[SwiggyError], cost: float, jitter: float
) -> None:
    clock = FakeClock()
    calls = 0

    async def attempt() -> str:
        nonlocal calls
        calls += 1
        clock.now += min(cost, retry.PER_CALL_TIMEOUT_SECONDS)
        if calls <= len(failures):
            raise failures[calls - 1]
        return "ok"

    async def main() -> None:
        with contextlib.suppress(SwiggyError):
            await retry.run_with_retry(
                attempt, retry_class="safe", clock=clock, sleep=clock.sleep, rng=FixedRng(jitter)
            )

    asyncio.run(main())
    assert calls <= retry.MAX_ATTEMPTS
    assert clock.now <= retry.BUDGET_SECONDS
