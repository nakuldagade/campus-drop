#!/usr/bin/env python3
"""PreToolUse(mcp__swiggy*): when Claude Code itself is connected to Swiggy MCP (via .mcp.json) for
exploring live tool schemas, allow read tools only. Block anything that places, pays, books or
changes the user's real Swiggy cart or addresses."""
import re
import sys
from _common import read_input, deny, ask

data = read_input()
tool = data.get("tool_name", "")

BLOCK = r"(place_food_order|place_event_order|book_table|checkout|confirm_order|check_payment_status|create_event_cart|create_cart)$"
ASK = r"(update_food_cart|flush_food_cart|apply_food_coupon|update_cart|clear_cart|create_address)$"

if re.search(BLOCK, tool):
    deny(f"{tool} places or pays for a real order. Claude Code may only explore read tools; humans place live orders through the app.")
if re.search(ASK, tool):
    ask(f"{tool} changes the real Swiggy cart or account of the signed-in human. Approve only if intended.")
sys.exit(0)
