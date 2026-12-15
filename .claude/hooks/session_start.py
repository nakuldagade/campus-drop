#!/usr/bin/env python3
"""SessionStart: give Claude the current branch, working-tree status, milestone progress and the golden rules."""
import os
import subprocess

root = os.environ.get("CLAUDE_PROJECT_DIR", os.getcwd())


def out(args):
    try:
        return subprocess.run(args, cwd=root, capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return ""


print("## Session context (from SessionStart hook)")
print(f"Branch: {out(['git', 'branch', '--show-current']) or 'n/a'}")
status = out(["git", "status", "--short"])
print("Uncommitted changes:\n" + (status[:1500] if status else "none"))
prog = os.path.join(root, "docs", "PROGRESS.md")
if os.path.exists(prog):
    with open(prog, encoding="utf-8") as f:
        print("\nLatest PROGRESS.md (top):\n" + "".join(f.readlines()[:40]))
print("\nReminders: backend-only external calls; confirmation token before any order; no blind retry of placement; "
      "Rs 1,000 cap and one restaurant per cart; MCP_MODE=fake for tests; Powered by Swiggy near Swiggy data; DPDP payload-free logs.")
