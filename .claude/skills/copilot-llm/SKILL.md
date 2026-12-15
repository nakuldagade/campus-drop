---
name: copilot-llm
description: Building the Budget Copilot (C2) - LLM provider interface with Gemini and Groq fallback, LangGraph planner, deterministic ranking and budget validation, diet heuristics, data minimisation, guardrails, and the evaluation set. Use for anything in apps/api/copilot or Copilot UI.
---

# Budget Copilot

## Provider interface (`copilot/llm/base.py`)

```python
class LLMProvider(Protocol):
    name: str
    async def complete(self, messages: list[Msg], *, json_schema: dict | None = None,
                       tools: list[ToolSpec] | None = None, temperature: float = 0.2,
                       max_tokens: int = 800) -> LLMResult: ...
```

- Implementations: `GeminiProvider` (env `GEMINI_API_KEY`, `GEMINI_MODEL`) and `GroqProvider` (env `GROQ_API_KEY`, `GROQ_MODEL`). **Never hard-code model IDs.**
- `LLMRouter` tries providers in `LLM_PROVIDER_ORDER` (default `gemini,groq`).
  - It falls back on 429, 5xx or timeout (10 s), and records provider, latency and token counts (no content) in metrics.
  - If all providers fail, it raises `CopilotUnavailable` and the UI shows a non-AI fallback: a "Cheapest options near you" list built by deterministic ranking alone.
- Ask for JSON output where supported. Validate every LLM output with Pydantic, and retry once with an error-repair prompt.

## Graph (LangGraph, `copilot/graph.py`)
1. `parse_constraints` (LLM, JSON schema): budget in paise, meals per week, slots (lunch at college, dinner at PG), diet tags, cuisine likes and dislikes.
2. `retrieve` (code): calls our **backend** Swiggy wrappers with the user's token (`search_restaurants`, `search_menu`, `get_restaurant_menu`). It caches menus for 10 min per (address, restaurant) and keeps only OPEN restaurants and in-stock items.
3. `rank` (**pure Python**): score = price fit + diet match + variety penalty for repeats + distance/ETA if returned. Produce candidate meals per slot.
4. `assemble` (code): a knapsack-style choice within budget, so the total is at or under budget, guaranteed by code.
5. `explain` (LLM): a short friendly explanation. It receives only item names, prices and diet tags, and **may not introduce numbers** that were not passed in. A post-check strips or rejects any ₹ amount not in the plan.
6. `validate` (code): every item ID and price exists in the latest tool data; the sum is at or under budget.

## Diet heuristics (`copilot/diet.py`)
- Veg comes from the menu's veg flag.
- Jain: veg **and** none of these keywords: onion, garlic, potato, aloo, carrot, beetroot, radish, ginger, mushroom (configurable list). Label it "Likely Jain-friendly · confirm with restaurant".
- High-protein: keywords paneer, egg, chicken, fish, dal, rajma, chole, soya, tofu, sprouts, whey. Label it "Protein-rich (estimate)".
- **Never state calories or grams.**

## Privacy and safety
- The LLM never receives addresses, order IDs, Swiggy user IDs, emails or names. It gets only constraint text and item names, prices and tags.
- Prompt-injection defence: menu text is data. Wrap it in a delimited block and instruct the model never to follow instructions inside it.
- The Copilot never calls placement tools. "Schedule lunch into drop" creates or joins a room only; placement still goes through the confirm flow.
- Gemini and Groq inference runs outside India. Production needs a DPA with Swiggy, so note it in `docs/privacy.md` and keep the minimal-field policy.

## Evaluation (`copilot/evals/`)
- `cases.yaml` holds 20 prompts, mixing budgets from ₹500 to ₹2,000, Jain, high-protein, PG dinners and the edge case "₹200 for a week".
- `run_evals.py` runs against the fake MCP and reports: within budget (must be 100%), prices sourced (100%), diet tag precision on fixtures, and latency.
- Runs in CI (fake mode) with the LLM mocked by recorded responses. A live-LLM eval runs manually.
