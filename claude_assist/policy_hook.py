#!/usr/bin/env python3
"""Claude Code PreToolUse hook: enforces the user's Claude Assist permissions.

Claude Code runs this before every Home Assistant tool call. The policy of
the current run (level and, for "control", the exposed entities) is in the
JSON file named by CLAUDE_ASSIST_POLICY. Exit code 2 blocks the call and
shows the reason to Claude. Without a readable policy every Home Assistant
tool call is blocked.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from policy import check_tool_call  # noqa: E402


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        print("Claude Assist: ungültige Hook-Eingabe.", file=sys.stderr)
        return 2
    tool_name = str(event.get("tool_name") or "")
    if not tool_name.startswith("mcp__"):
        return 0

    try:
        with open(os.environ["CLAUDE_ASSIST_POLICY"], encoding="utf-8") as fh:
            policy = json.load(fh)
    except (KeyError, OSError, ValueError):
        print("Claude Assist: keine Berechtigungen gefunden, Aufruf gesperrt.", file=sys.stderr)
        return 2

    reason = check_tool_call(
        policy.get("level", "none"),
        tool_name,
        event.get("tool_input") or {},
        policy.get("exposed_entities"),
    )
    if reason:
        print(f"Nicht erlaubt: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
