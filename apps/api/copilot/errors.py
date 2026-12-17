"""Copilot problem types (contract M2 section 2). Mapped to problem+json by core's one handler."""

from __future__ import annotations

from core.errors import DomainError, InternalError


class CopilotTurnLimit(DomainError):
    slug = "copilot-turn-limit"
    status = 429
    title = "Daily Copilot limit reached"
    default_detail = "You have used today's Copilot turns. They reset at midnight (IST)."


class CopilotUnavailable(DomainError):
    """Every LLM provider failed (or none is configured)."""

    slug = "copilot-unavailable"
    status = 503
    title = "Copilot is unavailable"
    default_detail = "The Copilot assistant is unavailable right now. Use the plan form instead."

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(detail, extra={"fallback": "use_form"})


class BudgetInfeasible(DomainError):
    slug = "budget-infeasible"
    status = 422
    title = "Budget too low"
    default_detail = "The cheapest matching meals cost more than your budget."

    def __init__(self, min_budget_paise: int, slots: list[str]) -> None:
        self.min_budget_paise = min_budget_paise
        super().__init__(extra={"min_budget_paise": min_budget_paise, "slots": slots})


class NoCandidates(DomainError):
    slug = "no-candidates"
    status = 422
    title = "No matching meals"
    default_detail = "No open restaurant has an orderable item that matches your diet."

    def __init__(self, slots: list[str]) -> None:
        super().__init__(extra={"slots": slots})


class AddressNotFound(DomainError):
    slug = "address-not-found"
    status = 422
    title = "Address not found"
    default_detail = "Pick one of your saved Swiggy addresses."


class PlanNotFound(DomainError):
    slug = "plan-not-found"
    status = 404
    title = "Plan not found"
    default_detail = "We could not find that plan."


class SwapNoAlternative(DomainError):
    slug = "swap-no-alternative"
    status = 409
    title = "No alternative"
    default_detail = "No other item keeps your plan within budget and diet."


class ScheduleNotAllowed(DomainError):
    slug = "schedule-not-allowed"
    status = 409
    title = "Cannot schedule this meal"
    default_detail = "This meal cannot be added to a drop."

    def __init__(self, reason: str, detail: str | None = None) -> None:
        self.reason = reason
        super().__init__(detail, extra={"reason": reason})


class PreconditionRequired(DomainError):
    slug = "precondition-required"
    status = 428
    title = "Precondition required"
    default_detail = "This request needs an Idempotency-Key header."


class ValidateFailed(InternalError):
    """The validate node found a selection that breaks provenance or budget. Always a bug."""


class ProfileIncomplete(DomainError):
    """Same slug as the M1 problem type (reused by schedule-lunch)."""

    slug = "profile-incomplete"
    status = 422
    title = "Finish your profile"
    default_detail = "Add your name and section in your profile first."


class CartReplaceAckRequired(DomainError):
    """Same slug as the M1 problem type: creating a room replaces the host's Swiggy cart."""

    slug = "cart-replace-ack-required"
    status = 422
    title = "Acknowledge cart replacement"
    default_detail = (
        "Creating a room replaces your current Swiggy cart at cut-off. Confirm to continue."
    )
