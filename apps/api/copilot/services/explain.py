"""The explain step: LLM text that passes the post-check, else the template."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import structlog

from copilot.errors import CopilotUnavailable
from copilot.llm.outputs import Explanation
from copilot.llm.prompts import explain_messages
from copilot.services import explain_check, template

if TYPE_CHECKING:
    from collections.abc import Sequence

    from copilot.domain import Constraints, Pick
    from copilot.llm.router import LLMRouter

logger = structlog.get_logger("copilot.explain")


@dataclass(frozen=True)
class Explained:
    text: str
    source: Literal["llm", "template"]
    llm_down: bool  # every provider failed (or none is configured)
    rejected: str = ""  # post-check reason when LLM text was dropped


async def explain(
    router: LLMRouter | None, c: Constraints, picks: Sequence[Pick], *, skip_llm: bool = False
) -> Explained:
    total = sum(p.candidate.price_paise for p in picks)
    fallback = template.explanation(picks, budget_paise=c.budget_paise, total_paise=total)
    if router is None or not router.available or skip_llm:
        return Explained(fallback, "template", llm_down=True)
    try:
        out, _provider = await router.complete_model(
            explain_messages(c, picks, total), Explanation, node="explain", max_tokens=400
        )
    except CopilotUnavailable:
        return Explained(fallback, "template", llm_down=True)
    allowed = template.allowed_amounts(picks, budget_paise=c.budget_paise, total_paise=total)
    result = explain_check.check(out.text, allowed, counts=[len(picks)])
    if not result.ok:
        logger.warning("copilot.explanation_rejected", reason=result.reason)
        return Explained(fallback, "template", llm_down=False, rejected=result.reason)
    return Explained(out.text.strip(), "llm", llm_down=False)
