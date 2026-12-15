#!/usr/bin/env python3
"""Stop: before Claude finishes a turn, run fast checks for the areas that changed.
Exit code 2 sends stderr back to Claude so it keeps working on the failures.
Skips when already re-entered (stop_hook_active) to avoid loops."""
import os
import shutil
import subprocess
import sys
from _common import read_input

data = read_input()
if data.get("stop_hook_active"):
    sys.exit(0)

root = os.environ.get("CLAUDE_PROJECT_DIR", os.getcwd())


def sh(args, cwd):
    try:
        p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=540)
        return p.returncode, (p.stdout + p.stderr)[-4000:]
    except Exception as e:
        return 0, f"(skipped: {e})"


rc, changed = sh(["git", "status", "--porcelain"], root)
if rc != 0 or not changed.strip():
    sys.exit(0)
api_changed = "apps/api/" in changed or "apps/fake-mcp/" in changed
web_changed = "apps/web/" in changed or "packages/api-client/" in changed

failures = []
api = os.path.join(root, "apps", "api")
web = os.path.join(root, "apps", "web")
if api_changed and os.path.isdir(api) and shutil.which("uv"):
    for args in (["uv", "run", "ruff", "check", "."],
                 ["uv", "run", "mypy", "."],
                 ["uv", "run", "pytest", "-q", "-x", "-m", "not e2e and not live"]):
        code, out = sh(args, api)
        if code != 0:
            failures.append(f"$ {' '.join(args)}  (apps/api)\n{out}")
            break
if web_changed and os.path.isdir(web) and shutil.which("pnpm"):
    for args in (["pnpm", "typecheck"], ["pnpm", "lint"], ["pnpm", "test", "--run"]):
        code, out = sh(args, web)
        if code != 0:
            failures.append(f"$ {' '.join(args)}  (apps/web)\n{out}")
            break

if failures:
    sys.stderr.write("Quality gate failed. Fix these before finishing:\n\n" + "\n\n".join(failures))
    sys.exit(2)
sys.exit(0)
