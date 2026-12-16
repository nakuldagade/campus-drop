# M1–M3 kickoff: team decisions (16 Dec 2026)

| Decision | Answer |
|---|---|
| Pace | Run M1 → M2 → M3 straight through. Each milestone gets a plan in `docs/plans/`, ship-check, a PROGRESS entry and a commit. There is no review stop between milestones; the team reviews at the end. We **still stop** for any new dependency and before any live placement call. |
| LLM client | Plain `httpx` against the Gemini and Groq REST APIs. No vendor SDKs. New backend deps approved: `langgraph` (named in the BUILD_PROMPT stack) and `PyYAML` (eval cases). |
| QR scanner | Browser-native `BarcodeDetector`, with a typed short-code fallback. No scanning library. |
| LLM keys | The team adds `GEMINI_API_KEY`, `GEMINI_MODEL`, `GROQ_API_KEY` and `GROQ_MODEL` to `.env`. Tests and CI use recorded responses. |
| Live tool contract | `docs/swiggy-live-tools-2026-12-16.md` (Food, Dineout, Scenes), transcribed from the team's `/mcp` session. |

Frontend `qrcode.react` is named in the BUILD_PROMPT stack, so it is pre-approved.
