---
name: new-mcp-tool
description: Step-by-step procedure to wrap a new Swiggy MCP tool in the backend (typed wrapper, retry class, fake-server fixture, tests, docs). Use when the user types /new-mcp-tool <server> <tool_name> or when a feature needs a Swiggy tool that has no wrapper yet.
---

# Wrap a new Swiggy MCP tool

Arguments: `<server>` (food, im, dineout or scenes) and `<tool_name>`.

1. **Read the contract:**
   - Fetch the tool's doc page: `https://mcp.swiggy.com/builders/docs/reference/<server>/<tool_name>.md` (the URL pattern is shown in the docs index).
   - Read its input schema from the cached `tools/list`.
   - Note its idempotency class: read, absolute-state mutation, or placement.
2. **Wrapper:** in `apps/api/swiggy/tools/<server>.py`, add an `async def <tool_name>(conn, **typed_args) -> <ToolName>Result`.
   - Use Pydantic input and output models with `extra="allow"`.
   - Call through `mcp_call(server, tool, args, retry_class=...)`.
   - Placement tools must use `retry_class="never"`, and the caller must hold a valid confirmation token.
3. **Fake server:**
   - Add the schema to `apps/fake-mcp/fixtures/tools_<server>.json`.
   - Add a scrubbed, fictional sample response and any scenario variants.
4. **Tests:**
   - Unit-test parsing of the sample and of an error result.
   - Integration-test against the fake server.
   - If it's a placement tool, add a concurrency test proving one order per confirmation.
5. **Docs:**
   - Add a row to `docs/api.md` (Swiggy tools used).
   - Update the `swiggy-mcp-integration` skill if you found new rules.
6. Run `ship-check` section 1.
