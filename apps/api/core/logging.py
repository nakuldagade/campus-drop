"""structlog JSON logging with a redaction processor (DPDP: logs are payload-free).

Allowed fields are correlation_id, tool, hashed_user, duration_ms, status and error_class.
Any key matching SENSITIVE_KEY (token, secret, password, authorization, code_verifier, otp,
email, cookie, session, address, phone, code, state) is dropped, at any depth.
"""

from __future__ import annotations

import logging
import re
import sys
from typing import TYPE_CHECKING, Any

import structlog
from django.conf import settings

if TYPE_CHECKING:
    from collections.abc import MutableMapping

SENSITIVE_KEY = re.compile(
    r"token|secret|password|authorization|verifier|otp|email|cookie|session|address|phone"
    r"|(^|_)code($|_)|(^|_)state($|_)",
    re.I,
)
_HANDLER_NAME = "campus-drop-json"


def _scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items() if not SENSITIVE_KEY.search(str(k))}
    if isinstance(value, list | tuple):
        return [_scrub(v) for v in value]
    return value


def redact_sensitive(
    logger: Any, method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Drop sensitive keys from the event dict (recursively)."""
    for key in list(event_dict):
        if SENSITIVE_KEY.search(str(key)):
            del event_dict[key]
        else:
            event_dict[key] = _scrub(event_dict[key])
    return event_dict


def drop_request_exceptions(
    logger: Any, method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """django.request logs the exception (its message may carry user input): drop it in prod."""
    if not settings.DEBUG and event_dict.get("logger") == "django.request":
        event_dict.pop("exc_info", None)
        event_dict.pop("exception", None)
    return event_dict


def _shared_processors() -> list[Any]:
    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        drop_request_exceptions,
        structlog.processors.format_exc_info,
        redact_sensitive,
    ]


# django.server (runserver) and uvicorn.access print the request line including the query
# string, which carries the OAuth ?code=&state= on the Swiggy callback.
PAYLOAD_LOGGERS = (
    "django.server",
    "uvicorn.access",
    "mcp",
    "mcp_types",
    "httpx2",
    "httpcore2",
    "httpx",
    "httpcore",
)


def configure_logging() -> None:
    """Idempotent. Routes structlog and stdlib logging through the same JSON pipeline."""
    structlog.configure(
        processors=[*_shared_processors(), structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=_shared_processors(),
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.JSONRenderer(),
        ],
    )
    root = logging.getLogger()
    for handler in list(root.handlers):
        if handler.get_name() == _HANDLER_NAME:
            root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stdout)
    handler.set_name(_HANDLER_NAME)
    handler.setFormatter(formatter)
    root.addHandler(handler)
    root.setLevel(getattr(settings, "LOG_LEVEL", "INFO"))
    # DPDP: HTTP and MCP SDK loggers emit request lines and JSON-RPC payloads at DEBUG.
    for name in PAYLOAD_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
