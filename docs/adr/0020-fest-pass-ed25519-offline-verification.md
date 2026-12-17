# ADR 0020: Fest QR pass with Ed25519 offline verification

- Status: Accepted
- Date: 2026-12-16
- Milestone: M3

## Context
BUILD_PROMPT §6.4:
- Free pass registration, one per verified student.
- A signed QR pass with a gate scanner view for volunteers.
- AC: pass registration is idempotent, and QR passes verify **offline** with a signed token.

Team decisions:
- The scanner uses the browser-native `BarcodeDetector`, with a typed short-code fallback.
- No scanning library.
- `qrcode.react` renders the pass.

`cryptography` is already a backend dependency. Gate Wi-Fi at a 1,000-person fest is unreliable.

## Decision
1. **Asymmetric signatures (Ed25519).**
   - The server signs with a private key from env `FEST_PASS_SIGNING_KEYS`: `kid:seed_b64url` entries, the first active, the rest verify-only for rotation.
   - Uses `cryptography.hazmat.primitives.asymmetric.ed25519`.
   - The scanner verifies with the **public** key, which is shipped in `GET fest/events/{slug}` (`verify_keys`). No secret ever reaches the browser.
   - `manage.py fest_keygen` prints a new key line.
2. **Token format:** `CDP1.<payload_b64url>.<sig_b64url>`. The signature is over the ASCII bytes `"CDP1." + payload_b64url`.
   - The payload is compact sorted-key JSON: `{"v":1,"k":kid,"e":event_slug,"p":pass_id,"c":short_code,"n":first_name,"vf":valid_from_epoch,"vu":valid_until_epoch}`.
   - No email, section or user id.
   - About 230 characters, which fits a medium QR (ECC M).
3. **Not stored.** Ed25519 signatures are deterministic, so `qr_payload` is re-signed from the `FestPass` row on read. Rotation means new reads carry the new `kid`; old QRs still verify while their `kid` is listed.
4. **Scanner** (`/fest/scan`, role volunteer, marshal or admin; mobile-first):
   - **Online first load:**
     - fetch the event, which carries the verify keys;
     - cache the keys and event slug in `localStorage`;
     - register no service worker in M3. The page must stay open, or be reopened from browser cache. Documented in the runbook.
   - **Camera:** `BarcodeDetector({formats:["qr_code"]})` on a `getUserMedia` video stream.
   - **Fallbacks:**
     - If `BarcodeDetector` is unavailable (iOS Safari, Firefox), the view shows a typed short-code entry, which needs to be online.
     - The volunteer can also type the QR text if a paste or keyboard scanner is used.
   - **Offline verification in the browser:**
     - `crypto.subtle.importKey("raw", pub, {name:"Ed25519"}, false, ["verify"])` and `crypto.subtle.verify`;
     - then check `e == slug` and `vf <= now <= vu`;
     - then a **local seen-set** (`localStorage`, per event) flags duplicates on this device.
     - Results: green "Valid: <first name>", amber "Already scanned on this device", red with the reason.
     - If WebCrypto Ed25519 is unsupported, it falls back to online `POST fest/passes/verify`.
   - **Sync:**
     - Scans made offline are queued (`{token, scanned_at}`).
     - They are POSTed to `fest/passes/verify` with `check_in=true` when back online.
     - The server is authoritative for cross-device duplicates and revocation.
     - The queue is cleared after a successful sync.
5. **Registration idempotency:**
   - The DB unique `(event, user)` is the guard; the second call returns the existing pass with 200.
   - Capacity is a counter on `FestEvent` under `select_for_update`, with the check `passes_issued <= pass_capacity`.
   - `short_code` is 8 Crockford base32 characters from `secrets`, unique per event.
6. **Limits of offline verification** are stated in the scanner UI: "Offline checks can't see passes revoked after you loaded this page or scans on other devices."

## Alternatives
- **HMAC-signed tokens.** Rejected: offline verification would need the secret in the browser, which means anyone could mint passes.
- **JWT library (PyJWT, jose).** Rejected: a new dependency for a fixed, tiny format.
- **Scanning library (zxing, html5-qrcode).** Rejected by the team. Native `BarcodeDetector` plus the typed fallback.
- **Storing the token.** Unnecessary, given deterministic signatures.
- **Service worker for full offline.** Deferred to M4 hardening. Keeping the page open covers gate use.

## Consequences
- Tests:
  - pytest: sign and verify round trip, tamper, wrong kid, rotation, expiry windows, idempotent registration under concurrency (`asyncio.gather`), capacity edge.
  - Vitest: the browser verifier with WebCrypto (Node 20+ supports Ed25519 in `crypto.subtle`), using vectors produced by the backend tests and committed as a JSON fixture.
  - Playwright `fest.spec.ts`: register, then show the QR, then verify by injecting the QR text into the scanner (no camera in CI), then go offline (`context.setOffline(true)`) and verify again, then go online and the sync posts.
- Browser support: WebCrypto Ed25519 is available in current Chrome, Edge, Firefox and Safari. Older browsers use online verification.
- Key loss invalidates every issued QR until re-issue. The runbook covers key backup and rotation.
