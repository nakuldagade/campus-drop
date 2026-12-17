"""Fake OAuth endpoints mirroring the live paths (docs/start/authenticate.md).

- GET  /.well-known/oauth-authorization-server   (RFC 8414)
- GET  /.well-known/oauth-protected-resource     (RFC 9728)
- POST /auth/register   RFC 7591 DCR (live body undocumented; we accept the RFC fields)
- GET  /auth/authorize  auto-approves (no phone/OTP) and redirects with code + state
- POST /auth/token      JSON body; authorization_code and refresh_token grants
- POST /auth/logout     Bearer; revokes the session
"""

from __future__ import annotations

import json
import os
from typing import Any
from urllib.parse import urlencode

from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from fake_mcp.state import ACCESS_TTL_SECONDS, REFRESH_EXPIRES_IN, FakeState

SCENARIO_HEADER = "x-fake-scenario"


def _base(request: Request) -> str:
    return f"{request.url.scheme}://{request.url.netloc}"


def _scenario(request: Request, state: FakeState, target: str) -> str | None:
    header = request.headers.get(SCENARIO_HEADER)
    if header:
        return header
    armed = state.take(target)
    return armed.name if armed else None


def _oauth_error(error: str, status: int, description: str) -> JSONResponse:
    return JSONResponse({"error": error, "error_description": description}, status_code=status)


def _state(request: Request) -> FakeState:
    state: FakeState = request.app.state.fake
    return state


async def authorization_server_metadata(request: Request) -> JSONResponse:
    base = _base(request)
    # In Docker the API reaches us as http://fake-mcp:8765 but the browser needs a host it can
    # resolve; only the browser-facing authorize endpoint uses the public base.
    public = os.environ.get("FAKE_PUBLIC_BASE_URL", "").rstrip("/") or base
    return JSONResponse(
        {
            "issuer": base,
            "authorization_endpoint": f"{public}/auth/authorize",
            "token_endpoint": f"{base}/auth/token",
            "registration_endpoint": f"{base}/auth/register",
            "revocation_endpoint": f"{base}/auth/logout",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": ["mcp:tools", "mcp:resources", "mcp:prompts"],
        }
    )


async def protected_resource_metadata(request: Request) -> JSONResponse:
    base = _base(request)
    return JSONResponse(
        {
            "resource": base,
            "authorization_servers": [base],
            "scopes_supported": ["mcp:tools", "mcp:resources", "mcp:prompts"],
            "bearer_methods_supported": ["header"],
        }
    )


async def _json_body(request: Request) -> dict[str, Any] | None:
    if not request.headers.get("content-type", "").startswith("application/json"):
        return None
    try:
        body = json.loads(await request.body())
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


async def register(request: Request) -> Response:
    state = _state(request)
    if _scenario(request, state, "register") == "server_error":
        state.bump("register")
        return _oauth_error("server_error", 500, "Fake registration failure")
    body = await _json_body(request)
    if body is None:
        return _oauth_error("invalid_client_metadata", 400, "JSON body required")
    redirect_uris = body.get("redirect_uris")
    if (
        not isinstance(redirect_uris, list)
        or not redirect_uris
        or not all(isinstance(u, str) and u for u in redirect_uris)
    ):
        return _oauth_error("invalid_redirect_uri", 400, "redirect_uris required")
    client = state.register(redirect_uris, str(body.get("client_name", "")))
    return JSONResponse(
        {
            "client_id": client.client_id,
            "client_id_issued_at": int(state.clock()),
            "client_name": client.client_name,
            "redirect_uris": client.redirect_uris,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
        status_code=201,
    )


async def authorize(request: Request) -> Response:
    state = _state(request)
    q = request.query_params
    client = state.clients.get(q.get("client_id", ""))
    redirect_uri = q.get("redirect_uri", "")
    if client is None or redirect_uri not in client.redirect_uris:
        # Never redirect to an unregistered URI (exact match, like live).
        return _oauth_error("invalid_request", 400, "Unknown client or redirect_uri")
    params: dict[str, str] = {}
    if q.get("state"):
        params["state"] = q["state"]
    if q.get("fake_deny") == "1":
        params["error"] = "access_denied"
        return RedirectResponse(f"{redirect_uri}?{urlencode(params)}", status_code=302)
    if (
        q.get("response_type") != "code"
        or q.get("code_challenge_method") != "S256"
        or not q.get("code_challenge")
    ):
        params["error"] = "invalid_request"
        return RedirectResponse(f"{redirect_uri}?{urlencode(params)}", status_code=302)
    code = state.issue_code(
        client.client_id, redirect_uri, q["code_challenge"], q.get("scope", "mcp:tools")
    )
    params["code"] = code
    return RedirectResponse(f"{redirect_uri}?{urlencode(params)}", status_code=302)


def _token_scenario_response(scenario: str | None, state: FakeState) -> Response | None:
    if scenario == "server_error":
        state.bump("token_error")
        return _oauth_error("server_error", 500, "Fake token endpoint failure")
    if scenario == "invalid_grant":
        state.bump("token_error")
        return _oauth_error("invalid_grant", 400, "Fake invalid grant")
    if scenario == "bad_json":
        return Response("not json", status_code=200, media_type="text/plain")
    return None


def _grant(body: dict[str, Any], state: FakeState) -> dict[str, Any] | Response:
    grant = body.get("grant_type")
    if grant == "authorization_code":
        result = state.exchange_code(
            str(body.get("code", "")),
            str(body.get("code_verifier", "")),
            str(body.get("redirect_uri", "")),
        )
        if result is None:
            return _oauth_error("invalid_grant", 400, "Invalid code, verifier or redirect_uri")
        access, refresh, scope = result
        return {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "Bearer",
            "expires_in": ACCESS_TTL_SECONDS,
            "scope": scope,
        }
    if grant == "refresh_token":
        rotated = state.refresh_grant(str(body.get("refresh_token", "")))
        if rotated is None:
            return _oauth_error("invalid_grant", 400, "Refresh token invalid or rotated")
        access, refresh = rotated
        return {
            "access_token": access,
            "token_type": "Bearer",
            "expires_in": REFRESH_EXPIRES_IN,
            "refresh_token": refresh,
        }
    return _oauth_error("unsupported_grant_type", 400, "Unsupported grant_type")


async def token(request: Request) -> Response:
    state = _state(request)
    scenario = _scenario(request, state, "token")
    early = _token_scenario_response(scenario, state)
    if early is not None:
        return early
    body = await _json_body(request)
    if body is None:
        return _oauth_error("invalid_request", 400, "JSON body required")
    payload = _grant(body, state)
    if isinstance(payload, Response):
        return payload
    if scenario == "no_expires_in":
        payload.pop("expires_in", None)
    return JSONResponse(payload)


async def logout(request: Request) -> Response:
    state = _state(request)
    if _scenario(request, state, "logout") == "server_error":
        state.bump("logout")
        return _oauth_error("server_error", 500, "Fake logout failure")
    auth = request.headers.get("authorization", "")
    token_value = auth[7:] if auth.lower().startswith("bearer ") else ""
    if not token_value or not state.logout(token_value):
        return _oauth_error("invalid_token", 401, "Unknown session")
    return JSONResponse({"success": True})


routes = [
    Route("/.well-known/oauth-authorization-server", authorization_server_metadata),
    Route("/.well-known/oauth-protected-resource", protected_resource_metadata),
    Route("/auth/register", register, methods=["POST"]),
    Route("/auth/authorize", authorize, methods=["GET"]),
    Route("/auth/token", token, methods=["POST"]),
    Route("/auth/logout", logout, methods=["POST"]),
]
