# Live Swiggy pass

One short run against the real Swiggy MCP, by a human, before the demo video. It does two jobs:
**answers the open live questions** (field names we guessed) and **gives the video its strongest
footage** (a real order, with the call panel reading "live Swiggy").

Everything before this was tested against the fake server. Nothing here is automated, on purpose:
CLAUDE.md rule 9 says live order tools are human-only, and OAuth needs your sign-in.

## Ground rules

- **You place the order.** Claude does not place, confirm or pay for anything on live Swiggy.
- **Cash on delivery only, one cheap item, under ₹1,000.** Never type a UPI ID. Never test the
  "UPI left unpaid" case live: it can leave a pending order that the MCP cannot cancel.
- **It is a real order.** Food is cooked and a rider is sent. Pick a saved address where someone can
  take delivery. There is no cancel tool; cancel from the Swiggy app if you must.
- **Do not hammer Swiggy.** Earlier in this project live mode answered "Swiggy is receiving too many
  requests" (HTTP 429). If you see it, stop for a few minutes. The call panel shows every call and
  retry. Do not leave Copilot or other pages auto-refreshing in the background.
- **Never edit `.env` for this.** The commands below set live mode for one shell only.
- Keep keys, tokens and the Supabase dashboard off screen if you are recording.

## 1. Start the API in live mode

Local Postgres, the real Swiggy MCP, console email (the sign-in code prints in this terminal):

```bash
cd /Users/nakuldagade/Desktop/campus-drop/apps/api
export PATH="/opt/homebrew/opt/postgresql@16/bin:$PATH"
export DATABASE_URL="postgres://$(whoami)@localhost:5432/campusdrop" DIRECT_DATABASE_URL="$DATABASE_URL"
export DB_SSLMODE=disable
export MCP_MODE=live SWIGGY_MCP_BASE=https://mcp.swiggy.com
export SWIGGY_OAUTH_REDIRECT_URI=http://localhost:8000/api/v1/auth/swiggy/callback
export EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
export GEMINI_MODEL=gemini-3.1-flash-lite GROQ_MODEL=openai/gpt-oss-20b
export FEST_PASS_SIGNING_KEYS="$(cat ~/.campus-drop-fest-key)"
uv run python manage.py runserver 8000
```

`~/.campus-drop-fest-key` exists if you ever ran `scripts/dev-api-local.sh`; if not, create one
with `uv run python manage.py fest_keygen | tail -1 > ~/.campus-drop-fest-key`.

In a second terminal run the web app with the call panel switched on
(`VITE_SHOW_CALL_PANEL=true pnpm -C apps/web dev`) and open http://localhost:5173.
The call panel (bottom right, once signed in) should say **live Swiggy**. If it says "test double", you are still on the
fake server. Without the panel, the API terminal logs show the same calls.

## 2. Connect Swiggy (OAuth, you sign in)

1. Sign in to the app with a demo or college email.
2. **Profile → Connect Swiggy.** Swiggy's own sign-in page opens. Sign in there yourself.
3. If Swiggy rejects the redirect URI (`localhost:8000`) or client registration fails, **stop and
   note the exact error text**. Swiggy may only accept registered redirect URIs, and that decides
   whether a deployed demo can use live mode at all.

## 3. Record the response shapes (read-only, no values)

```bash
cd /Users/nakuldagade/Desktop/campus-drop/apps/api
uv run python manage.py swiggy_live_probe --email YOUR_SIGN_IN_EMAIL
```

(with the same `export`s as step 1 in that shell). It calls only read tools
(`get_addresses`, `search_restaurants`, `get_restaurant_menu`, `get_food_orders`,
`track_food_order`) and prints **field names and types, never names, addresses, ids or amounts**.
The only values it prints are status words under keys such as `orderStatus`.

Paste the output into the Claude session. It answers these open items from
`docs/swiggy-dependencies.md`:

| Open item | Where it shows |
|---|---|
| `get_food_orders` field names (`placedAt`, total, restaurant id/name) | the `get_food_orders` section |
| Live tracking status words | the `track_food_order` section (needs an active order, see step 4) |
| Menu and search fields we depend on | the `get_restaurant_menu` and `search_restaurants` sections |

Two items cannot be read without an order: run the probe a second time while the order is active,
and the `confirm_order` result for an unpaid UPI order stays unverified (see ground rules).

## 4. Place one real COD order through the app

1. **Drop → Start a room** (a drop must still be open; use step 2 of the pre-flight checklist in `docs/DEMO.md` to open one).
2. Pick one restaurant, add one cheap item, then **Lock room** and **Sync cart**.
3. Check the total in the confirm sheet and choose cash on delivery, then tap **Place order (cash on delivery)**. This is the step only you do.
4. Watch the call panel while it runs. Note any red rows and any "tries" above 1.
5. Open **Order** and watch tracking. Re-run the probe now: `track_food_order` has live data.
6. Hand over at the pickup point (or the marshal screen) to finish the story, or cancel in the
   Swiggy app.

## 5. What to hand back

- The probe output, before and after the order.
- Whether anything on the order screen (items, total, fees, status text) looked wrong.
- Screenshots of the call panel in live mode (it holds no personal data).
- Any error text, with the correlation id from the API terminal.

From that, Claude fixes any field names that differ from our guesses, updates the "To verify against
live" table, and adds a result note to `docs/PROGRESS.md`.

## 6. Recording the video

- Use the live order as the centre of scene 1 in `docs/DEMO.md`, and caption it plainly:
  "Live Swiggy MCP, real COD order". Keep the fake-server footage captioned "Swiggy MCP test double".
- Do not claim the app is official or endorsed by Swiggy (the concept banner stays visible).
- Record from the local dev build: the call panel is not in a production build, and it only shows
  when the web app is started with `VITE_SHOW_CALL_PANEL=true`.
