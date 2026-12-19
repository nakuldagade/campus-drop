"""Last outcome per outbound provider, held in this process's memory only.

Written by callers that talk to an outside service (the Copilot LLM router today), read by
`/readyz`. It stores a provider name, a status, a fixed reason code such as `http_404` or
`timeout`, and a time. Never a payload, a key, a URL or a model reply. A restart clears it, and
each worker process keeps its own copy, so it reports what this process has seen recently.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

Status = Literal["ok", "error"]


@dataclass(frozen=True)
class Outcome:
    status: Status
    reason: str | None
    at: datetime


_lock = threading.Lock()
_last: dict[str, Outcome] = {}


def record(provider: str, *, ok: bool, reason: str | None = None) -> None:
    """Remember the latest result for `provider`. `reason` is a short fixed code, never content."""
    outcome = Outcome("ok" if ok else "error", None if ok else (reason or "error")[:64], _now())
    with _lock:
        _last[provider] = outcome


def last(provider: str) -> Outcome | None:
    with _lock:
        return _last.get(provider)


def reset() -> None:
    """Forget everything (tests)."""
    with _lock:
        _last.clear()


def _now() -> datetime:
    return datetime.now(UTC)
