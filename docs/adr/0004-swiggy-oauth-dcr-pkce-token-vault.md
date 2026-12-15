# ADR 0004: Swiggy OAuth (DCR, PKCE, server-side state, token vault with Fernet rotation)

- Status: Accepted
- Date: 2026-12-15
- Milestone: M0

## Context
Swiggy MCP uses OAuth 2.1 with PKCE. The `swiggy-mcp-integration` skill and the Builders Club "Authenticate" page describe the flow. The phone number and OTP are entered on Swiggy's page. Tokens must never reach the browser, logs or git. Live-doc findings recorded in `docs/plans/M0-plan.md` (items 4 to 6):
- Access tokens last 5 days. The refresh example returns 30 days.
- The refresh token currently equals the new access token.
- The refresh body may include an optional `user_id`.
- The token request examples show no `client_id`.
- **The DCR request and response bodies and the logout body are not documented.**
- The authorize example uses `scope=mcp:tools`. We ask for `mcp:tools mcp:resources mcp:prompts`; both are valid.

## Decision
All of this lives in `apps/api/swiggy/oauth.py` and `vault.py`, and runs only on the backend.

1. **Discovery.** `GET {SWIGGY_MCP_BASE}/.well-known/oauth-authorization-server`, cached in process for 1 h. Endpoint URLs are taken from the metadata; the documented paths (`/auth/register`, `/auth/authorize`, `/auth/token`, `/auth/logout`) are only fallbacks.
2. **DCR once per environment.** `SwiggyOAuthClient` holds one row per `(issuer, redirect_uri)`.
   - If no row exists, the first `GET swiggy/connect` registers. A `pg_advisory_xact_lock` inside the transaction serialises concurrent first registrations.
   - The management command `swiggy_register_client` does the same explicitly.
   - Request: RFC 7591 with `redirect_uris=[SWIGGY_OAUTH_REDIRECT_URI]`, `grant_types=["authorization_code","refresh_token"]`, `response_types=["code"]`, `token_endpoint_auth_method="none"`, `client_name="Campus Drop by INNOVENTORS"`. **The exact accepted fields are to be confirmed against live.**
   - We persist `client_id`. If a `client_secret` is ever returned, it is stored vault-encrypted.
3. **Authorize (PKCE S256).**
   - `code_verifier`: 64 random URL-safe characters. `code_challenge = BASE64URL(SHA256(verifier))`. `state`: 32 random bytes, URL-safe.
   - The authorize URL carries `response_type=code`, `client_id`, `redirect_uri`, `code_challenge`, `code_challenge_method=S256`, `state` and `scope=SWIGGY_OAUTH_SCOPES`.
4. **Server-side state.** An `OAuthState` row binds the attempt to the signed-in user:
   - `state_hash = HMAC(HASH_PEPPER, state)`
   - `code_verifier` encrypted by the vault
   - optional `return_to`, which must be a relative app path
   - `expires_at = now + 10 min`, plus `consumed_at`
5. **Callback** (`GET /api/v1/auth/swiggy/callback`). The redirect URI must match exactly: `http://localhost:8000/api/v1/auth/swiggy/callback` locally.
   - Look up the state by hash with `select_for_update`. Require it to be unexpired and unconsumed, and require its user to equal `request.user`. Mark it consumed **before** the exchange, so it is single use.
   - Exchange immediately (the code lives 120 s): `POST token_endpoint` with a **JSON body** `{grant_type:"authorization_code", code, code_verifier, redirect_uri, client_id}`. The token examples show no `client_id`; we send it as OAuth 2.1 public clients require. **To confirm against live**; drop it if rejected.
   - Redirect only to fixed `FRONTEND_ORIGIN` paths (see `docs/api-contract-m0.md`). There is never an open redirect.
6. **Token storage.**
   - `SwiggyConnection` is one row per user. Access and refresh tokens are kept as `BinaryField` Fernet ciphertext.
   - `expires_at = now + expires_in` from **each** response; a lifetime is never assumed. If `expires_in` is missing, the connection is treated as expiring now and refreshed on next use. That fallback is to be revisited after live confirmation.
   - Both tokens are persisted even when they are equal.
   - If the token response contains a Swiggy user id, it is stored only as `HMAC-SHA256(HASH_PEPPER, id)`.
7. **Vault.** `MultiFernet([Fernet(k) for k in FERNET_KEYS.split(",")])`, newest key first.
   - `encrypt(str) -> bytes`, `decrypt(bytes) -> str`.
   - The management command `rotate_fernet` calls `MultiFernet.rotate` on every ciphertext column. A retired key is removed only after rotation completes.
   - A decrypt failure (`InvalidToken`) is treated as `SwiggyReauthRequired`, and the error is logged without data.
8. **Refresh** when `expires_at - now <= 60 s`.
   - The refresh runs inside `transaction.atomic()` with `select_for_update()` on the connection row. After taking the lock it **re-checks** expiry, because another worker may already have refreshed.
   - It calls the token endpoint with `{grant_type:"refresh_token", refresh_token}` (10 s timeout) and writes the new access token, refresh token and `expires_at` in the same transaction.
   - The critical section runs in `sync_to_async(thread_sensitive=False)` with a sync httpx client, so the row lock and the HTTP call share one DB transaction.
   - `invalid_grant` wipes the tokens, sets `revoked_at` and `revoked_reason="invalid_grant"`, and raises `SwiggyReauthRequired`, with no retry. A 5xx is retried with the ADR 0006 backoff.
9. **Logout / disconnect.** `POST {base}/auth/logout` with the access token as a Bearer header. **The body is undocumented; to confirm against live.**
   - Whatever the upstream result, we then wipe both ciphertexts and set `revoked_at` in one transaction.
   - The upstream outcome (`upstream_revoked: bool`) is returned to the caller and audited without payload.
   - `DELETE /me` performs the same disconnect first.
10. **Never** log or return tokens, codes, verifiers, state values or client secrets. The structlog redaction processor drops matching keys.

## Alternatives
- **State in a signed session cookie.** Allowed by the skill, but rejected: DB rows give single-use enforcement, expiry purge and binding to the user that survives session rotation.
- **Plain Fernet with one key.** Rejected: there is no rotation path after a key leak.
- **Postgres `pgcrypto` encryption.** Rejected: the key would be sent in SQL and DB logs, and it is harder to rotate.
- **Refresh lock with a status column (no row lock across HTTP).** Considered. `select_for_update` is simpler and the refresh call is short (10 s cap). Revisit if pooler transaction time becomes a problem.
- **Applying for a static client id.** Not possible: Swiggy uses DCR and does not issue client ids manually.

## Consequences
- The first live connect in each environment performs DCR. Findings about the DCR, token and logout bodies are written back into the `swiggy-mcp-integration` skill and `PROGRESS.md`.
- A hosted environment needs its HTTPS redirect URI registered with builders@swiggy.in (M5) **and** a new DCR row, because the key is `(issuer, redirect_uri)`.
- A refresh-token storm (many workers hitting expiry together) is serialised by the row lock. The runbook gets a section on it.
- Retention (supabase-postgres skill): `OAuthState` rows are purged after 1 day, and revoked connections have their tokens wiped immediately.
- `SameSite=Lax` (ADR 0002) is required so the session cookie reaches the callback.
