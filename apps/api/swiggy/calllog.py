"""DEV ONLY: the last Swiggy MCP calls, in this process's memory, for the web call panel.

Filled by `SwiggyMcp._record` only when `settings.DEBUG` is true, and read by
`GET /dev/swiggy/calls` (itself mounted only under DEBUG). It stores exactly what the payload-free
`swiggy.mcp_call` log line already carries: server, tool, status, duration, attempts and an error
class name, keyed by hashed user. Never arguments, results, tokens or names. Bounded, per process,
cleared on restart.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime

MAX_CALLS = 200


@dataclass(frozen=True)
class Call:
    seq: int
    at: datetime
    server: str
    tool: str
    status: str  # "ok" | "error"
    duration_ms: int
    attempts: int
    error_class: str


class _State:
    seq = 0


_lock = threading.Lock()
_calls: deque[tuple[str, Call]] = deque(maxlen=MAX_CALLS)  # (hashed_user, call)
_state = _State()


def add(
    hashed_user: str,
    *,
    server: str,
    tool: str,
    status: str,
    duration_ms: int,
    attempts: int,
    error_class: str = "",
) -> Call:
    with _lock:
        _state.seq += 1
        call = Call(
            seq=_state.seq,
            at=datetime.now(UTC),
            server=server,
            tool=tool[:64],
            status=status,
            duration_ms=duration_ms,
            attempts=attempts,
            error_class=error_class,
        )
        _calls.append((hashed_user, call))
        return call


def since(hashed_user: str, seq: int = 0, limit: int = 100) -> tuple[list[Call], int]:
    """This user's calls newer than `seq` (oldest first, at most `limit`) and the latest number.

    A `seq` above the latest means this process restarted since the client last asked, so the
    client starts over from the buffer's start instead of waiting forever.
    """
    with _lock:
        latest = _state.seq
        floor = 0 if seq > latest else seq
        mine = [c for user, c in _calls if user == hashed_user and c.seq > floor]
    return mine[-limit:], latest


def reset() -> None:
    with _lock:
        _calls.clear()
        _state.seq = 0
