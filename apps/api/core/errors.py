"""RFC 7807 problem+json: the single place where errors become HTTP responses (ADR 0006).

Other apps (e.g. swiggy) raise subclasses of DomainError; one handler maps them all. Responses
never contain stack traces, upstream payloads or tokens.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import structlog
from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from ninja.errors import AuthenticationError, AuthorizationError, HttpError
from ninja.errors import ValidationError as NinjaValidationError

if TYPE_CHECKING:
    from ninja import NinjaAPI

PROBLEM_TYPE_PREFIX = "urn:campus-drop:problem:"
PROBLEM_CONTENT_TYPE = "application/problem+json"
logger = structlog.get_logger(__name__)


class DomainError(Exception):
    """Base for all expected, user-facing failures. Subclass and set the class attributes."""

    slug: str = "internal-error"
    status: int = 500
    title: str = "Something went wrong"
    default_detail: str = "An unexpected error occurred."

    def __init__(
        self,
        detail: str | None = None,
        *,
        retry_after_seconds: int | None = None,
        errors: list[dict[str, Any]] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        self.detail = detail or self.default_detail
        self.retry_after_seconds = retry_after_seconds
        self.errors = errors
        self.extra = extra or {}
        super().__init__(self.slug)


def _simple(slug: str, status: int, title: str, detail: str) -> type[DomainError]:
    name = "".join(p.capitalize() for p in slug.split("-"))
    return type(
        name,
        (DomainError,),
        {"slug": slug, "status": status, "title": title, "default_detail": detail},
    )


class ValidationProblem(DomainError):
    slug = "validation-error"
    status = 422
    title = "Validation failed"
    default_detail = "The request could not be validated."


class Unauthenticated(DomainError):
    slug = "unauthenticated"
    status = 401
    title = "Sign in required"
    default_detail = "You need to sign in to do this."


class CsrfFailed(DomainError):
    slug = "csrf-failed"
    status = 403
    title = "CSRF check failed"
    default_detail = "The CSRF token is missing or invalid."


class Forbidden(DomainError):
    slug = "forbidden"
    status = 403
    title = "Not allowed"
    default_detail = "You do not have permission to do this."


class AccountDisabled(DomainError):
    slug = "account-disabled"
    status = 403
    title = "Account disabled"
    default_detail = "This account has been disabled."


class NotFound(DomainError):
    slug = "not-found"
    status = 404
    title = "Not found"
    default_detail = "The requested resource was not found."


class RateLimited(DomainError):
    slug = "rate-limited"
    status = 429
    title = "Too many requests"
    default_detail = "You are doing that too often. Please try again later."


class EmailDomainNotAllowed(DomainError):
    slug = "email-domain-not-allowed"
    status = 422
    title = "Email domain not allowed"
    default_detail = "Use your SVKM college email (@svkmmumbai.onmicrosoft.com)"


class OtpInvalid(DomainError):
    slug = "otp-invalid"
    status = 400
    title = "Invalid code"
    default_detail = "That code is wrong or has expired. Request a new one."


class OtpAttemptsExceeded(DomainError):
    slug = "otp-attempts-exceeded"
    status = 429
    title = "Too many wrong codes"
    default_detail = "Too many wrong attempts. Request a new code."


class OtpCooldown(DomainError):
    slug = "otp-cooldown"
    status = 429
    title = "Please wait before requesting another code"
    default_detail = "A code was sent a moment ago. Wait a minute before asking for another."


class EmailUnavailable(DomainError):
    slug = "email-unavailable"
    status = 503
    title = "Email could not be sent"
    default_detail = "We could not send the email right now. Please try again shortly."


class IdempotencyKeyReused(DomainError):
    slug = "idempotency-key-reused"
    status = 422
    title = "Idempotency key reused"
    default_detail = "This Idempotency-Key was already used with a different request."


class IdempotencyInProgress(DomainError):
    slug = "idempotency-in-progress"
    status = 409
    title = "Request in progress"
    default_detail = "The original request with this Idempotency-Key is still being processed."


class InternalError(DomainError):
    slug = "internal-error"
    status = 500
    title = "Internal error"
    default_detail = "Something went wrong on our side. Quote the correlation ID if you contact us."


def current_correlation_id(request: HttpRequest | None = None) -> str:
    rid = getattr(request, "correlation_id", None) if request is not None else None
    if rid:
        return str(rid)
    return str(structlog.contextvars.get_contextvars().get("correlation_id", ""))


def problem_response(
    request: HttpRequest | None,
    *,
    slug: str,
    status: int,
    title: str,
    detail: str,
    errors: list[dict[str, Any]] | None = None,
    retry_after_seconds: int | None = None,
    extra: dict[str, Any] | None = None,
) -> HttpResponse:
    body: dict[str, Any] = {
        "type": f"{PROBLEM_TYPE_PREFIX}{slug}",
        "title": title,
        "status": status,
        "detail": detail,
        "correlation_id": current_correlation_id(request),
    }
    if errors is not None:
        body["errors"] = errors
    if retry_after_seconds is not None:
        body["retry_after_seconds"] = retry_after_seconds
    if extra:
        body.update(extra)
    response = HttpResponse(json.dumps(body), status=status, content_type=PROBLEM_CONTENT_TYPE)
    if retry_after_seconds is not None:
        response["Retry-After"] = str(max(int(retry_after_seconds), 1))
    return response


def domain_error_response(request: HttpRequest | None, exc: DomainError) -> HttpResponse:
    return problem_response(
        request,
        slug=exc.slug,
        status=exc.status,
        title=exc.title,
        detail=exc.detail,
        errors=exc.errors,
        retry_after_seconds=exc.retry_after_seconds,
        extra=exc.extra,
    )


def _clean_loc(loc: list[Any]) -> list[str]:
    parts = [str(part) for part in loc]
    # Ninja nests a single body model under its parameter name ("payload"); the contract does not.
    if len(parts) > 1 and parts[0] == "body" and parts[1] == "payload":
        del parts[1]
    return parts


def _clean_validation_errors(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep only loc/msg/type: never echo the submitted input back."""
    return [
        {
            "loc": _clean_loc(list(err.get("loc", []))),
            "msg": str(err.get("msg", "Invalid value")),
            "type": str(err.get("type", "value_error")),
        }
        for err in raw
    ]


def csrf_failure_view(request: HttpRequest, reason: str = "") -> HttpResponse:
    return domain_error_response(request, CsrfFailed())


def not_found_view(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    return domain_error_response(request, NotFound())


def server_error_view(request: HttpRequest) -> HttpResponse:
    return domain_error_response(request, InternalError())


def register_handlers(api: NinjaAPI) -> None:
    """Install the problem+json handlers on a NinjaAPI instance."""

    @api.exception_handler(DomainError)
    def _domain(request: HttpRequest, exc: DomainError) -> HttpResponse:
        return domain_error_response(request, exc)

    @api.exception_handler(NinjaValidationError)
    def _validation(request: HttpRequest, exc: NinjaValidationError) -> HttpResponse:
        return domain_error_response(
            request, ValidationProblem(errors=_clean_validation_errors(exc.errors))
        )

    @api.exception_handler(AuthenticationError)
    def _authn(request: HttpRequest, exc: AuthenticationError) -> HttpResponse:
        return domain_error_response(request, Unauthenticated())

    @api.exception_handler(AuthorizationError)
    def _authz(request: HttpRequest, exc: AuthorizationError) -> HttpResponse:
        return domain_error_response(request, Forbidden())

    @api.exception_handler(Http404)
    def _404(request: HttpRequest, exc: Http404) -> HttpResponse:
        return domain_error_response(request, NotFound())

    @api.exception_handler(HttpError)
    def _http(request: HttpRequest, exc: HttpError) -> HttpResponse:
        status = exc.status_code
        return problem_response(
            request,
            slug="not-found" if status == 404 else "internal-error",
            status=status,
            title="Request failed",
            detail="The request could not be completed.",
        )

    @api.exception_handler(Exception)
    def _unhandled(request: HttpRequest, exc: Exception) -> HttpResponse:
        # Class name only: tracebacks can carry personal data. DEBUG adds exc_info for developers.
        logger.error(
            "unhandled_exception", error_class=type(exc).__name__, exc_info=bool(settings.DEBUG)
        )
        return domain_error_response(request, InternalError())
