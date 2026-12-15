# ADR 0007: Live updates by short polling behind a transport interface

- Status: Accepted
- Date: 2026-12-15
- Milestone: M0 (interface); used from M1

## Context
Three screens need near-live data:
- The group room (members adding items).
- Order tracking. Swiggy permits **no faster than one poll every 10 s**.
- UPI payment status. The server gives `pollingIntervalInMs` and `maxTimeToPollForInMs`; `check_payment_status` long-polls for about 19 s.

The hosting options (ADR 0008) include serverless functions. The Supabase transaction pooler forbids `LISTEN/NOTIFY` (ADR 0003).

## Decision
- **Short polling over plain HTTP GETs**, driven by TanStack Query `refetchInterval`, behind a frontend interface in `src/lib/live/transport.ts`:
  ```ts
  interface LiveTransport {
    subscribe<T>(key: QueryKey, fetcher: () => Promise<T>, policy: PollPolicy): Unsubscribe;
  }
  type PollPolicy =
    | { kind: "room" }                    // 2500 ms (2–3 s band)
    | { kind: "tracking" }                // max(server hint, 10000 ms); never below 10 s
    | { kind: "payment"; nextPollAfterMs: number }; // exactly the server-provided interval
  ```
  - The implementation clamps intervals: tracking can never go below 10 000 ms, whatever a caller passes.
  - It pauses when the tab is hidden and when offline, and stops on terminal states.
- The **backend also enforces** the floors:
  - The tracking endpoint serves a cached result if called within 10 s of the last upstream `track_food_order` for that order. The upstream call rate is therefore capped server-side even if a client misbehaves.
  - Payment-status endpoints perform **at most one** upstream long-poll per request and return `next_poll_after_ms`.
- Room state uses `GET rooms/{code}/state?since=<version>`. It returns `204`/"unchanged" cheaply when the version has not moved (M1 contract).
- M0 ships only the interface and its unit tests. No M0 screen needs live updates; the Swiggy status refetch after the OAuth callback is a one-shot query.

## Alternatives
- **Server-Sent Events.** Better latency, but needs long-lived connections, which are a poor fit for serverless and for transaction pooling. It can be swapped in later behind `LiveTransport`.
- **WebSockets (Django Channels).** Rejected: new infrastructure (a Redis channel layer) and dependencies, with no benefit at pilot scale.
- **Supabase Realtime.** Rejected: the browser must never talk to Supabase (CLAUDE.md rule 1).

## Consequences
- Works on any host, including Vercel Python within function timeouts, given one long-poll per request.
- More request volume: with 2.5 s room polling, a 5-member room makes about 2 req/s. Room-state requests must be cheap (indexed version check, no upstream call).
- Hook tests (Vitest) assert the intervals: room 2–3 s, tracking ≥ 10 s, payment equal to the server value.
