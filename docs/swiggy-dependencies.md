# What needs Swiggy-internal support

This list feeds the deck's Execution slide. The app builds the UX for each item and labels it in the UI. None of these are faked.

| Capability | Why we need it | What the MCP offers today (v1) | Workaround in the app |
|---|---|---|---|
| Scheduled / slot delivery | Drops timed to each section's break | `place_food_order` is immediate only | The host places the order at cut-off after confirming |
| Multi-user shared cart and split checkout | Group orders | Carts bind to one user and one restaurant | Members' picks are merged into the host's cart; the split ledger is ours |
| Dispatch batching to a campus geofence | Several orders per rider trip | Not exposed | The drop manifest shows potential pooling, labelled "Needs Swiggy integration" |
| Cart cap above ₹1,000 | Larger group orders | ₹1,000 cap on Builders Club orders | Split into a second room and host |
| Student pricing / Student Rewards verification hooks | Student offers in drops | Coupons only as returned by `fetch_food_coupons` | Show only returned coupons |
| Listing a campus fest on Scenes | Trinity passes on Scenes | Discovery and booking of existing events only | Our own free-pass registration and QR, with nearby Scenes events |
