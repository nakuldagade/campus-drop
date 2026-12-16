# ADR 0014: Room live updates by polling with `version` / `since`

- Status: Accepted
- Date: 2026-12-16
- Milestone: M1 (refines ADR 0007)

## Context
ADR 0007 chose short polling (room screen 2–3 s) behind `LiveTransport`. M1 needs the exact contract. A 5-member room at 2.5 s makes about 2 req/s, so each poll must be cheap and must never call Swiggy.

## Decision
1. `GET rooms/{code}/state?since=<int>` returns:
   - **204** with header `X-Room-Version` when `since == room.version`;
   - otherwise **200** with the full `RoomState` and `X-Room-Version`.
2. **Cost:**
   - One query loads the room (`select_related(drop, drop__pickup_point)`) plus the membership check.
   - The lazy cut-off check runs (ADR 0013).
   - On 204, it returns immediately.
   - On 200, it runs two more queries (members with aggregated subtotals, lines) and reads `synced_snapshot` from the row.
   - **No Swiggy call, no menu fetch.**
3. **Version** (`GroupRoom.version`) increments on every mutation:
   - lines;
   - membership, including split moves, which bump both rooms;
   - status;
   - sync, coupon and payment method.
   It is the only change signal. `If-Match` on `PUT lines` uses the same number.
4. **Client** (`useRoomState`):
   - Uses TanStack Query with `refetchInterval: 2500` through `LiveTransport` `{kind:"room"}`.
   - Passes `since` = the last seen version.
   - Keeps the cached data on 204.
   - Pauses when the tab is hidden or offline.
   - Stops polling when the room reaches PENDING_PAYMENT or later. The order screens take over with their own policies: payment ≥ 5 s, tracking ≥ 10 s.
   - After its own mutation, it sets the query data from the mutation response. There is no extra fetch.
5. **Conflicts:** a 412 `version-conflict` on `PUT lines` makes the client refetch state, reapply the member's intended lines (its own lines only) and retry once. A second conflict shows "Someone just changed the room, please check your items."

## Alternatives
- **ETag / If-None-Match with 304.** Equivalent, but `since` is explicit in the OpenAPI and easier for the generated client. 304 handling in `fetch` is also opaque.
- **Per-line diffs.** Rejected: the full state is small (≤ 30 lines × members), and diffs add client complexity.
- **SSE.** Deferred, per ADR 0007.

## Consequences
- The rate limit is 90/min/user on `state`, which leaves headroom over 24/min at 2.5 s.
- A Vitest hook test asserts the 2500 ms interval, the `since` propagation, 204 handling and the stop at PENDING_PAYMENT.
- A pytest test asserts that `state` performs no MCP call (the fake client counts calls).
