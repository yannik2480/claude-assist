"""Confirmations and phone approvals for Claude Assist .

Two independent gates, both enforced in the PreToolUse hook:

* Confirmation in the chat: tools matching ``confirm_tools`` are blocked the
  first time. Claude has to describe the change and ask. Only if the user's
  next message agrees does the add-on allow exactly those tools for that turn.
* Approval on the phone: actions matching ``approval_actions`` (tools or
  ``domain.service`` of a service call) send an actionable notification to the
  configured phones and wait for "Erlauben". Without an answer the call is
  refused. By default only for requests from voice satellites.

Patterns use shell wildcards (``*``). Tool patterns name the full Claude Code
tool name (``mcp__home-assistant__ha_config_set_*``); action patterns name a
service (``lock.*``, ``alarm_control_panel.alarm_disarm``).
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
from pathlib import Path
from typing import Any

HA = "mcp__home-assistant__"

# Changes to the configuration and to existing notes. Adding notes to Trilium
# stays free, like Bernd's Trilium rules say.
DEFAULT_CONFIRM_TOOLS = [
    HA + "ha_config_set_*",
    HA + "ha_config_remove_*",
    HA + "ha_config_delete_*",
    HA + "ha_set_entity",
    HA + "ha_set_device",
    HA + "ha_set_area_or_floor",
    HA + "ha_set_zone",
    HA + "ha_set_integration",
    HA + "ha_remove_entity",
    HA + "ha_remove_device",
    HA + "ha_remove_area_or_floor",
    HA + "ha_remove_zone",
    HA + "ha_remove_helpers_integrations",
    HA + "ha_manage_*",
    HA + "ha_restart",
    HA + "ha_reload_core",
    HA + "ha_delete_file",
    "mcp__trilium__set_note_content",
    "mcp__trilium__edit_note_content",
    "mcp__trilium__delete_note",
    "mcp__trilium__delete_attribute",
]

DEFAULT_APPROVAL_ACTIONS = [
    "lock.*",
    "alarm_control_panel.*",
    HA + "ha_config_remove_*",
    HA + "ha_config_delete_*",
    HA + "ha_remove_*",
    HA + "ha_restart",
    "mcp__trilium__delete_note",
]

_PROXIES = {"ha_call_read_tool", "ha_call_write_tool", "ha_call_delete_tool"}

_YES = re.compile(
    r"^\W*(ja|jo|jep|jawohl|klar|gerne|gern|ok|okay|okey|mach|mach das|mach es|machs|"
    r"bitte|einverstanden|bestätigt|bestaetigt|passt|los|go|yes|yep|sure|do it|"
    r"freigegeben|erlaubt|zustimmen|stimmt)\b",
    re.IGNORECASE,
)


def is_affirmative(text: str) -> bool:
    return bool(_YES.match(text or ""))


def _as_obj(value: Any) -> Any:
    if isinstance(value, str) and value.strip()[:1] in "{[":
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def effective_call(tool_name: str, tool_input: Any) -> tuple[str, dict[str, Any]]:
    """Resolve ha-mcp's proxy tools to the tool they really call."""
    args = tool_input if isinstance(tool_input, dict) else {}
    if tool_name.startswith(HA) and tool_name[len(HA):] in _PROXIES:
        inner = str(args.get("name") or args.get("tool_name") or "").strip()
        if inner:
            inner_args = _as_obj(args.get("arguments") or args.get("args") or {})
            name = inner if inner.startswith("mcp__") else HA + inner
            return name, inner_args if isinstance(inner_args, dict) else {}
    return tool_name, args


def service_actions(tool_name: str, args: dict[str, Any]) -> list[str]:
    """``domain.service`` of every service a call would run."""
    out: list[str] = []
    if tool_name == HA + "ha_call_service":
        domain = str(args.get("domain") or "").strip()
        service = str(args.get("service") or "").strip()
        if domain and service:
            out.append(f"{domain}.{service}")
    elif tool_name == HA + "ha_bulk_control":
        operations = _as_obj(args.get("operations")) or []
        if isinstance(operations, list):
            for op in operations:
                op = _as_obj(op)
                if not isinstance(op, dict):
                    continue
                action = str(op.get("action") or args.get("action") or "").strip()
                entities = op.get("entity_id") or []
                if isinstance(entities, str):
                    entities = [entities]
                for entity_id in entities:
                    domain = str(entity_id).split(".", 1)[0]
                    if action:
                        out.append(f"{domain}.{action}")
    return out


def matches(patterns: list[str], tool_name: str, actions: list[str]) -> bool:
    for pattern in patterns:
        if fnmatch.fnmatchcase(tool_name, pattern):
            return True
        if any(fnmatch.fnmatchcase(a, pattern) for a in actions):
            return True
    return False


def describe(tool_name: str, args: dict[str, Any], actions: list[str]) -> str:
    """Short human description for the notification."""
    if actions:
        data = _as_obj(args.get("data"))
        data = data if isinstance(data, dict) else {}
        value = args.get("entity_id") or data.get("entity_id")
        if not value and isinstance(args.get("operations"), (list, str)):
            value = [
                e
                for op in (_as_obj(args["operations"]) or [])
                if isinstance(op, dict)
                for e in ([op.get("entity_id")] if isinstance(op.get("entity_id"), str) else op.get("entity_id") or [])
            ]
        target = value if isinstance(value, str) else ", ".join(map(str, value or []))
        text = ", ".join(sorted(set(actions)))
        return f"{text} ({target})" if target else text
    short = tool_name.split("__", 2)[-1]
    detail = ""
    for key in ("entity_id", "automation_id", "script_id", "noteId", "target", "url_path", "helper_id"):
        if args.get(key):
            detail = str(args[key])[:80]
            break
    return f"{short} {detail}".strip()


def pending_path(directory: Path, conversation_id: str) -> Path:
    digest = hashlib.sha256(conversation_id.encode("utf-8")).hexdigest()[:32]
    return directory / f"{digest}.json"


def add_pending(path: Path, tool_name: str) -> None:
    try:
        tools = json.loads(path.read_text(encoding="utf-8")).get("tools", [])
    except (OSError, ValueError):
        tools = []
    if tool_name not in tools:
        tools.append(tool_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"tools": tools}), encoding="utf-8")


def take_pending(path: Path) -> list[str]:
    """Read and remove the tools waiting for confirmation."""
    try:
        tools = json.loads(path.read_text(encoding="utf-8")).get("tools", [])
    except (OSError, ValueError):
        tools = []
    path.unlink(missing_ok=True)
    return [str(t) for t in tools]


# --- Phone approval ---------------------------------------------------------


async def ask_phone(
    token: str,
    notify_services: list[str],
    title: str,
    message: str,
    timeout: float,
    ws_url: str = "ws://supervisor/core/websocket",
) -> bool | None:
    """Send an actionable notification and wait. True: allowed, False: denied,
    None: no answer within the timeout or no phone reachable."""
    import asyncio
    import secrets

    from aiohttp import ClientSession, WSMsgType

    rid = secrets.token_hex(6)
    ok_action, no_action = f"CA_OK_{rid}", f"CA_NO_{rid}"
    tag = f"claude-assist-{rid}"
    async with ClientSession() as session:
        async with session.ws_connect(ws_url, heartbeat=20) as ws:
            await ws.receive_json()  # auth_required
            await ws.send_json({"type": "auth", "access_token": token})
            if (await ws.receive_json()).get("type") != "auth_ok":
                return None
            await ws.send_json(
                {"id": 1, "type": "subscribe_events", "event_type": "mobile_app_notification_action"}
            )
            sent = 0
            for n, full in enumerate(notify_services, start=2):
                domain, _, service = full.partition(".")
                if domain != "notify" or not service:
                    continue
                await ws.send_json(
                    {
                        "id": n,
                        "type": "call_service",
                        "domain": "notify",
                        "service": service,
                        "service_data": {
                            "title": title,
                            "message": message,
                            "data": {
                                "tag": tag,
                                "priority": "high",
                                "ttl": 0,
                                "importance": "high",
                                "actions": [
                                    {"action": no_action, "title": "Ablehnen"},
                                    {"action": ok_action, "title": "Erlauben"},
                                ],
                            },
                        },
                    }
                )
                sent += 1
            if not sent:
                return None

            result: bool | None = None
            loop = asyncio.get_running_loop()
            deadline = loop.time() + timeout
            while (remaining := deadline - loop.time()) > 0:
                try:
                    msg = await ws.receive(timeout=remaining)
                except asyncio.TimeoutError:
                    break
                if msg.type != WSMsgType.TEXT:
                    break
                data = json.loads(msg.data)
                if data.get("type") != "event":
                    continue
                action = (data.get("event") or {}).get("data", {}).get("action")
                if action == ok_action:
                    result = True
                    break
                if action == no_action:
                    result = False
                    break

            # Remove the notification from every phone.
            for n, full in enumerate(notify_services, start=100):
                domain, _, service = full.partition(".")
                if domain == "notify" and service:
                    await ws.send_json(
                        {
                            "id": n,
                            "type": "call_service",
                            "domain": "notify",
                            "service": service,
                            "service_data": {"message": "clear_notification", "data": {"tag": tag}},
                        }
                    )
            await asyncio.sleep(0.3)
            return result
