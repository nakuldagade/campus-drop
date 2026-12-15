#!/usr/bin/env python3
"""PreToolUse(Edit|Write|MultiEdit): enforce backend-only external calls and keep secrets out of code."""
import re
import sys
from _common import read_input, deny

data = read_input()
ti = data.get("tool_input") or {}
path = (ti.get("file_path") or "").replace("\\", "/")

parts = [ti.get("content") or "", ti.get("new_string") or ""]
for e in ti.get("edits") or []:
    parts.append(e.get("new_string") or "")
text = "\n".join(parts)

name = path.rsplit("/", 1)[-1]
if re.fullmatch(r"\.env(\..+)?", name) and name != ".env.example":
    deny("Do not write .env files. Add keys to .env.example with placeholder values; humans fill real secrets locally.")

SECRET_PATTERNS = [
    (r"AIza[0-9A-Za-z_\-]{30,}", "Looks like a Google/Gemini API key."),
    (r"gsk_[0-9A-Za-z]{20,}", "Looks like a Groq API key."),
    (r"sk-[A-Za-z0-9]{20,}", "Looks like an API secret key."),
    (r"eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{10,}", "Looks like a JWT/access token."),
    (r"postgres(ql)?://[^\s:]+:[^\s@]+@", "Looks like a database URL with a password."),
]
if not path.endswith(".env.example"):
    for pat, why in SECRET_PATTERNS:
        if re.search(pat, text):
            deny(f"{why} Secrets belong in env vars, never in code or docs.")

if "/apps/web/" in f"/{path}" or path.startswith("apps/web/"):
    FRONTEND_FORBIDDEN = [
        (r"mcp\.swiggy\.com", "The frontend must not reference Swiggy MCP. Call our /api/v1 endpoints; the backend talks to Swiggy."),
        (r"@supabase/supabase-js|createClient\(\s*['\"]https://[a-z0-9]+\.supabase\.co", "The frontend must not talk to Supabase. All data goes through the Django API."),
        (r"generativelanguage\.googleapis\.com|@google/generative-ai|@google/genai|groq-sdk|api\.groq\.com", "LLM calls belong in the backend (copilot app)."),
        (r"(access_token|refresh_token|code_verifier)", "Swiggy tokens must never exist in frontend code."),
        (r"VITE_[A-Z_]*(KEY|SECRET|TOKEN)", "Vite env vars ship to the browser. Never expose keys or tokens."),
    ]
    for pat, why in FRONTEND_FORBIDDEN:
        if re.search(pat, text):
            deny(why)

sys.exit(0)
