# ADR 0005: MCP client (transport per token, tools/list registry, fake/live parity)

- Status: Accepted
- Date: 2026-12-15
- Milestone: M0

## Context
- Swiggy exposes four Streamable HTTP MCP servers: `/food`, `/im`, `/dineout` and `/scenes`.
- The bearer token is captured when a transport is created. The transport is stateless and has no session ID.
- `tools/list` is **per user** and may add or omit tools (M0 plan finding 7).
- Results may arrive as `structuredContent` or as content blocks. A domain failure can arrive as HTTP 200 with `success:false` (finding 3).
- All automated tests run against `apps/fake-mcp` (`MCP_MODE=fake`).

## Decision
`apps/api/swiggy/client.py` and `registry.py`:

1. **SDK.** The Python `mcp` SDK: `streamablehttp_client(url, headers={"Authorization": f"Bearer {token}"})`, then `ClientSession`, `await session.initialize()`, then `list_tools` / `call_tool`.
   - `url = f"{SWIGGY_MCP_BASE}/{server}"` with `server` in `{food, im, dineout, scenes}`.
2. **New transport per token, never reused.**
   - A `McpSessionFactory` opens one transport and session per (user connection, server, unit of work), typically one API request, as an `async with` scope.
   - It first ensures the token is fresh (ADR 0004).
   - After any refresh, or after a 401 / -32001, the scope is closed and a **new** transport is built. A started transport is never reused.
   - Sessions are never shared across users or across requests.
3. **Correlation id per call.**
   - Every `call_tool` and `list_tools` gets a fresh UUID4 `correlation_id`, bound in structlog contextvars together with the request's `X-Request-ID`.
   - One `AuditEvent` row and one log line are written per call: `correlation_id`, server, tool, `hashed_user`, `duration_ms`, status and error class. No payloads.
   - Whether Swiggy accepts an upstream request-id header is **to confirm against live**. We do not depend on it.
4. **Registry.**
   - `tools/list` is fetched lazily per (connection, server), follows `nextCursor` pagination, and is cached for **10 min** in process (keyed by connection id, never shared between users).
   - Because the list is per user, no tool list is hard-coded. Wrappers declare the tools they **require**.
   - If a required tool is missing, the client raises `SwiggyToolUnavailable` (a subclass of `SwiggyClientError`) and logs it at error level.
   - Arguments are validated with `jsonschema` (the validator class chosen from the schema's `$schema`, Draft 2020-12 by default) before every call. A validation failure is a `SwiggyClientError` and makes no upstream call.
   - The dev explorer (`GET dev/swiggy/tools`) reads through the same registry. `refresh=true` bypasses the cache.
5. **Result parsing.**
   - Read `structuredContent` if present. Otherwise read the **first content block**: a `text` block is parsed as JSON when it parses, otherwise kept as text.
   - Then apply the domain checks: `isError: true`, or an envelope `{success:false, error:{message, reportId, reportHint}}`, raises `SwiggyToolError` (terminal; ADR 0006).
   - `reportId` is logged (it is an upstream support id, not personal data). `message` is mapped to known user copy and is never logged verbatim.
   - Typed wrappers (`swiggy/tools/<server>.py`, from M1) parse into Pydantic models with `extra="allow"`.
6. **Fake/live parity.** One code path; only configuration differs.
   - `MCP_MODE=fake` requires `SWIGGY_MCP_BASE` to be a `localhost`/`127.0.0.1` URL (default `http://localhost:8765`).
   - `MCP_MODE=live` requires `https://mcp.swiggy.com`.
   - Settings refuse to boot on a mismatch. Test settings force fake.
   - The fake server serves the same four mounts, the same OAuth paths and `tools/list` fixtures recorded from live (scrubbed), with `X-Fake-Scenario` switches.
   - A manual contract job diffs the fixtures against live `tools/list`.

## Alternatives
- **Long-lived pooled sessions per user.** Rejected: the token is fixed at transport creation and refresh would leave stale transports. The saving (one `initialize` round trip) is small.
- **Raw httpx JSON-RPC client.** Rejected: it reimplements the protocol, and Swiggy's docs target the SDK.
- **Hard-coded tool schemas.** Rejected: `tools/list` is per user and changes. Fixtures exist only for the fake server and contract tests.
- **Cache in a shared Django cache.** Deferred: the in-process cache is enough at pilot scale. A cold cache costs one `tools/list` per server.

## Consequences
- Each request that uses Swiggy pays one `initialize` round trip per server touched. That is acceptable; measure p95 in M4.
- A missing required tool becomes a loud, user-visible "Swiggy feature unavailable" error rather than a silent failure.
- Multi-worker deployments hold separate registry caches. Each worker refetches at most every 10 min per connection.
- The explorer page doubles as a live check that `tools/list` works for all four servers (M0 exit criterion).
