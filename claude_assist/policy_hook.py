#!/usr/bin/env python3
"""Claude Code PreToolUse hook: enforces the user's Claude Assist permissions.

Claude Code runs this before every MCP tool call. The policy of the current
run (level, exposed entities, additional MCP servers, confirmation and phone
approval settings) is in the JSON file named by CLAUDE_ASSIST_POLICY. Exit
code 2 blocks the call and shows the reason to Claude. Without a readable
policy every call is blocked.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gate import (  # noqa: E402
    add_pending,
    ask_phone,
    describe,
    effective_call,
    exempt,
    matches,
    service_actions,
)
from policy import check_tool_call  # noqa: E402


def block(reason: str) -> int:
    print(reason, file=sys.stderr)
    return 2


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return block("Claude Assist: ungültige Hook-Eingabe.")
    tool_name = str(event.get("tool_name") or "")
    if not tool_name.startswith("mcp__"):
        return 0

    try:
        with open(os.environ["CLAUDE_ASSIST_POLICY"], encoding="utf-8") as fh:
            policy = json.load(fh)
    except (KeyError, OSError, ValueError):
        return block("Claude Assist: keine Berechtigungen gefunden, Aufruf gesperrt.")

    tool_input = event.get("tool_input") or {}

    # 1. Permission level (Home Assistant tools) and additional MCP servers.
    if tool_name.startswith("mcp__home-assistant__"):
        reason = check_tool_call(
            policy.get("level", "none"), tool_name, tool_input, policy.get("exposed_entities")
        )
        if reason:
            return block(f"Nicht erlaubt: {reason}")
    else:
        server = tool_name[len("mcp__"):].split("__", 1)[0]
        if server not in (policy.get("extra_servers") or []):
            return block(
                f"Nicht erlaubt: Die Werkzeuge des MCP-Servers '{server}' sind für diesen Nutzer gesperrt."
            )

    name, args = effective_call(tool_name, tool_input)
    actions = service_actions(name, args)

    # 2. Confirmation in the chat.
    confirm = policy.get("confirm") or {}
    if (
        confirm.get("enabled")
        and matches(confirm.get("patterns") or [], name, actions)
        and not exempt(confirm.get("exempt") or [], name, args)
    ):
        if not confirm.get("allow_all") and name not in (confirm.get("allowed") or []):
            if confirm.get("pending_file"):
                add_pending(Path(confirm["pending_file"]), name)
            return block(
                "Bestätigung erforderlich: Diese Änderung darf erst nach Zustimmung des Nutzers "
                "ausgeführt werden. Beschreibe ihm kurz und verständlich, was du tun willst, und "
                "frage mit einer Ja/Nein-Frage, ob du das machen sollst. Antworte danach nichts "
                "weiter. Stimmt er zu, rufe dasselbe Werkzeug mit denselben Angaben noch einmal "
                "auf. Diese Bestätigung geschieht im Chat, nicht auf dem Handy."
            )

    # 3. Approval on the phone.
    approval = policy.get("approval") or {}
    if approval.get("required") and matches(approval.get("patterns") or [], name, actions):
        token = os.environ.get("CLAUDE_ASSIST_HA_TOKEN") or os.environ.get("SUPERVISOR_TOKEN")
        if not token:
            return block("Nicht erlaubt: Die Freigabe per Handy ist nicht verfügbar (kein Zugang zu Home Assistant).")
        source = approval.get("source") or "Claude Assist"
        try:
            answer = asyncio.run(
                ask_phone(
                    token,
                    approval.get("notify") or [],
                    "Claude Assist: Freigabe nötig",
                    f"{source} möchte: {describe(name, args, actions)}",
                    float(approval.get("timeout") or 60),
                    os.environ.get("CLAUDE_ASSIST_WS_URL", "ws://supervisor/core/websocket"),
                )
            )
        except Exception as err:  # noqa: BLE001 - never let an error allow the call
            return block(f"Nicht erlaubt: Die Freigabe per Handy ist fehlgeschlagen ({err}).")
        if answer is True:
            return 0
        if answer is False:
            return block("Nicht erlaubt: Der Besitzer hat die Aktion auf dem Handy abgelehnt. Sag das dem Nutzer.")
        return block(
            "Nicht erlaubt: Die Aktion braucht eine Freigabe auf dem Handy des Besitzers, und die kam "
            "nicht rechtzeitig. Sag dem Nutzer, dass die Freigabe nicht erteilt wurde."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
