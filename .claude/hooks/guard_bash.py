#!/usr/bin/env python3
"""PreToolUse(Bash): block destructive, secret-leaking or production-touching commands."""
import re
import sys
from _common import read_input, deny, ask

data = read_input()
cmd = (data.get("tool_input") or {}).get("command", "")

DENY = [
    (r"rm\s+-rf\s+(/|~|\$HOME|\.\s*$|\*)", "Refusing a broad rm -rf."),
    (r"git\s+push\s+.*(--force|-f)\b", "Force-push is not allowed. Open a PR instead."),
    (r"git\s+push\s+\S+\s+(main|master)\b", "Never push directly to main. Use a feature branch."),
    (r"git\s+add\s+(.*\s)?\.env(\.local|\.prod|\.production)?(\s|$)", "Never stage .env files."),
    (r"\b(cat|less|more|head|tail|type)\s+[^|;]*\.env(\s|$)", "Do not print .env. Read .env.example instead."),
    (r"\b(printenv|env)\b\s*$", "Do not dump environment variables (secrets)."),
    (r"echo\s+.*\$(SWIGGY|GEMINI|GROQ|DATABASE|DJANGO_SECRET|FERNET|HASH_PEPPER)", "Do not echo secrets."),
    (r"curl\s+.*mcp\.swiggy\.com.*(Authorization|Bearer)", "Do not call live Swiggy MCP with a token from the shell. Use the backend wrappers or MCP_MODE=fake."),
    (r"(curl|wget|http|httpie|python3?\s+-c|node\s+-e).*(place_food_order|place_event_order|book_table|confirm_order)", "Live order or booking tools may not be invoked from the shell. A human runs live orders through the app UI."),
    (r"\b(npm|pnpm)\s+publish\b", "Publishing packages is not allowed."),
]
ASK = [
    (r"\bvercel\b.*--prod", "Production deploy to Vercel needs human approval."),
    (r"(render|railway|fly)\s+.*deploy", "Production deploy needs human approval."),
    (r"manage\.py\s+(flush|reset_db|sqlflush)", "This wipes the database. Confirm it is the local dev DB."),
    (r"DROP\s+(TABLE|DATABASE|SCHEMA)", "Destructive SQL needs approval."),
    (r"MCP_MODE=live", "Switching to live Swiggy MCP. Confirm no automated order placement will run."),
]

for pat, why in DENY:
    if re.search(pat, cmd, re.IGNORECASE):
        deny(why)
for pat, why in ASK:
    if re.search(pat, cmd, re.IGNORECASE):
        ask(why)
sys.exit(0)
