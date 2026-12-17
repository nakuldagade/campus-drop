"""Copilot turn budget: COPILOT_DAILY_TURNS (30) per user per IST day (contract M2 section 1).

Plan, chat and swap each consume one turn, whether or not the LLM is used. The 31st returns
429 copilot-turn-limit with retry_after_seconds up to IST midnight.

core.ratelimit (django-ratelimit) windows are aligned to the epoch with a per-key offset, not to
IST midnight, and cannot be read without incrementing, so the counter lives here on the same
Django cache, keyed by hashed user and IST date (no raw user id in cache keys).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.utils import timezone

from copilot import conf
from copilot.errors import CopilotTurnLimit
from core.hashing import hash_user_id

if TYPE_CHECKING:
    from core.models import User

IST = ZoneInfo("Asia/Kolkata")


def ist_today(now: datetime | None = None) -> date:
    return (now or timezone.now()).astimezone(IST).date()


def seconds_to_ist_midnight(now: datetime | None = None) -> int:
    current = (now or timezone.now()).astimezone(IST)
    midnight = datetime.combine(current.date() + timedelta(days=1), time(0), tzinfo=IST)
    return max(1, int((midnight - current).total_seconds()))


def _key(user: User, now: datetime | None) -> str:
    return f"copilot:turns:{hash_user_id(user.pk)}:{ist_today(now).isoformat()}"


def used(user: User, now: datetime | None = None) -> int:
    value = cache.get(_key(user, now), 0)
    return int(value) if isinstance(value, int) else 0


def left(user: User, now: datetime | None = None) -> int:
    return max(0, conf.planner().daily_turns - used(user, now))


def consume(user: User, now: datetime | None = None) -> int:
    """Count one turn. Returns turns left after it; raises CopilotTurnLimit when none are left."""
    limit = conf.planner().daily_turns
    key = _key(user, now)
    ttl = seconds_to_ist_midnight(now) + 60
    cache.add(key, 0, ttl)
    current = cache.get(key, 0)
    if isinstance(current, int) and current >= limit:
        raise CopilotTurnLimit(retry_after_seconds=seconds_to_ist_midnight(now))
    try:
        count = cache.incr(key)
    except ValueError:  # expired between add and incr
        cache.set(key, 1, ttl)
        count = 1
    return max(0, limit - int(count))
