# What needs Swiggy-internal support

This list feeds the deck's Execution slide. For each item, the app builds the UX and labels it in the UI ("Needs Swiggy integration" or "Requires Swiggy dispatch integration"). **None of these are faked.**

Updated 2026-12-16 from the live tool contract (`docs/swiggy-live-tools-2026-12-16.md`) and the M1–M3 plans.

## Swiggy-internal capabilities

| Capability | Why we need it | What the MCP offers today (v1) | Workaround in the app | UI label / where |
|---|---|---|---|---|
| Scheduled / slot delivery | Drops timed to each section's break | `place_food_order` is immediate only | The host places the order at cut-off after confirming. Timing is ours (ADR 0013) | Drop timeline note |
| Multi-user shared cart and split checkout | Group orders | Carts bind to one user and one restaurant. A different restaurant silently replaces the cart | Members' picks are merged into the host's cart after a flush. The split ledger is ours, and we never move money (ADR 0015, 0017) | Room "How group orders work" |
| Dispatch batching to a campus geofence | Several orders per rider trip | Not exposed | The drop manifest shows potential pooling | "Requires Swiggy dispatch integration" on Home, drop and marshal |
| Rider handover at a campus pickup point (gate 1 marshal) | Riders are stopped at gates 1 and 2 | Delivery goes to a saved address only; no handover hook | A saved "Gate 1" address plus our pickup code and marshal console | Marshal console note |
| Campus pickup address without the host's phone | Hosts need a campus address | `create_address` needs a phone number. We do not use it | The host picks an existing saved address at campus (ADR 0015) | Address picker hint |
| Student pricing / Student Rewards verification hooks | Student offers in drops | Coupons only as returned by `fetch_food_coupons` | Show only returned coupons. Never show a suggested coupon (`coupon_discount=0`) as applied | Coupon picker |
| Order cancellation through MCP | Host mistakes | No cancel tool | Copy: "Cancel from the Swiggy app." We never show a phone number | Order screen |
| Push events (webhooks) for payment and tracking | Fewer polls, faster updates | Pull only (`check_payment_status` instant; `track_food_order`) | Poll at ≥ 5 s for payment and ≥ 10 s for tracking, enforced server-side (ADR 0016, 0007) | — |
| Idempotency key or client reference on placement tools (`place_food_order`, `book_table`, `place_event_order`) | Safe recovery from ambiguous outcomes | None. Food can be checked via `get_food_orders(activeOnly)`. Dineout and Scenes lookups need an `orderId` we may not have | Check-then-retry for food. `unknown` with Swiggy-app copy for Dineout and Scenes, with no re-send (ADR 0012, 0022) | "We're checking your order" |
| Listing a campus fest on Scenes | Trinity passes on Scenes | Discovery and booking of existing events only | Our own free-pass registration with an Ed25519-signed QR, plus nearby Scenes events (ADR 0020) | "Needs Swiggy integration" card on the Fest page |
| Campus food-court and canteen vendors on Swiggy | Fest and daily canteen pre-orders through Swiggy | The outsourced canteen and fest stalls are not on Swiggy | Our own pre-orders on the drop rails, labelled "Not a Swiggy order", pay at pickup (ADR 0021) | Food-court label |
| Structured diet attributes (Jain, protein) | Copilot diet filters | Only a veg flag on menu items | Keyword heuristics labelled "Likely Jain-friendly" and "Protein-rich (estimate)". No nutrition facts (ADR 0019) | Copilot diet chips |

## Our own policies (not Swiggy limits)
Recorded so the deck does not present them as Swiggy constraints.

| Policy | Source | Note |
|---|---|---|
| ₹1,000 cart cap per drop room (on the estimate and on Swiggy's `to_pay`) | CLAUDE.md rule 4, BUILD_PROMPT §2.4 | **Swiggy states no cart-value limit** in the `place_food_order` description (live, 16 Dec). The cap is our pilot risk control. Over the cap, the group splits into a second room with a second host |
| One restaurant per room | Product rule, matching Swiggy cart semantics | Swiggy enforces it by replacing the cart |
| Dineout: FREE deals only in-app (M3) | ADR 0022 | Paid deals are supported by MCP. We route them to the Swiggy app to keep M3 small |
| Item customisation (variants and addons) not supported in M1 | ADR 0015 | Supported by MCP. Deferred by us |
| No `intentApp` mobile UPI in M1; QR bridge only | ADR 0015, 0016 | Supported by MCP |

## To verify against live (lane A, 2026-12-17)
| Item | What we do now | Verify |
|---|---|---|
| `client_id` on the refresh grant | Sent (OAuth 2.1 public client) | Drop it if live rejects it |
| `get_food_orders` field names used for check-then-retry matching | `restaurantId`/`restaurantName`, `placedAt` (epoch s/ms or ISO), `orderTotal`/`totalAmount` | A human records one live response |
| `check_payment_status` confirmation flag | `requiresConfirmation` (fake), also `requires_confirmation`/`needsConfirmation` | Live name unknown |
| Dineout `get_payment_options` arguments | `{}` (schema provisional) | Re-record from live `tools/list` |


## Fest Mode (M3)
| Capability | Status in the product |
|---|---|
| Listing Trinity on Swiggy Scenes (partner onboarding) | Labelled "Needs Swiggy integration" |
| Campus food-court and canteen vendors on Swiggy | Our own pre-orders, labelled "Not a Swiggy order" |
| Idempotency key or client reference on `book_table` and `place_event_order` | Without an `orderId` an ambiguous outcome stays `unknown` and is never re-sent |
