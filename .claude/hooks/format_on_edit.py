#!/usr/bin/env python3
"""PostToolUse(Edit|Write|MultiEdit): best-effort formatting of the edited file. Never blocks."""
import os
import shutil
import subprocess
import sys
from _common import read_input

data = read_input()
path = (data.get("tool_input") or {}).get("file_path") or ""
root = os.environ.get("CLAUDE_PROJECT_DIR", os.getcwd())


def run(args, cwd):
    try:
        subprocess.run(args, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    except Exception:
        pass


if path.endswith(".py") and shutil.which("uv"):
    api = os.path.join(root, "apps", "api")
    cwd = api if os.path.isdir(api) else root
    run(["uv", "run", "ruff", "format", path], cwd)
    run(["uv", "run", "ruff", "check", "--fix", path], cwd)
elif path.endswith((".ts", ".tsx", ".css", ".json", ".md")) and shutil.which("pnpm"):
    web = os.path.join(root, "apps", "web")
    cwd = web if os.path.isdir(web) else root
    run(["pnpm", "exec", "prettier", "--write", path], cwd)
    if path.endswith((".ts", ".tsx")):
        run(["pnpm", "exec", "eslint", "--fix", path], cwd)
sys.exit(0)
