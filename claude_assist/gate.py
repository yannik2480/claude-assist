"""Confirmations and phone approvals for Claude Assist .

Two independent gates, both enforced in the PreToolUse hook:

* Confirmation in the chat: tools matching ``confirm_tools`` are blocked the
  first time. Claude has to describe the change and ask. When the user agrees,
  the add-on allows exactly those tools for that turn. A blocked tool keeps
  waiting for ``confirm_keep_minutes`` (questions in between don't cancel it,
  a clear "no" does). Calls matching ``confirm_exempt`` (``tool:action``, e.g.
  read-only actions of ``ha_manage_*``) never need a confirmation.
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
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

HA = "mcp__home-assistant__"

# Changes to the Home Assistant configuration. Tools of additional MCP servers
# are not in the defaults; add them to the option if they need confirmation.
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
]

# Read-only actions of tools in the confirm list. Pattern: ``<tool>:<action>``,
# where <action> is the call's ``action`` (or ``mode``) argument, "" if absent.
_READ_ACTIONS = {
    "ha_manage_pipeline": ["list", "get"],
    "ha_manage_backup": ["list", "view", "diff"],
    "ha_manage_updates": ["", "list", "get"],
    "ha_manage_theme": ["list", "get_engine_theme"],
    "ha_manage_blueprints": ["list", "get", "substitute"],
    "ha_manage_energy_prefs": ["get"],
    "ha_manage_logs": ["recorder/list_statistic_ids", "recorder/validate_statistics"],
}
DEFAULT_CONFIRM_EXEMPT = [
    f"{HA}{tool}:{action}" for tool, actions in _READ_ACTIONS.items() for action in actions
]

# Calls that only read. After web content in a conversation, everything else
# needs a confirmation (web_guard). Calls matching confirm_exempt count too.
READ_ONLY_TOOLS = [
    HA + "ha_get_*",
    HA + "ha_config_get_*",
    HA + "ha_config_list_*",
    HA + "ha_list_*",
    HA + "ha_search*",
    HA + "ha_eval_template",
    HA + "ha_read_file",
    "mcp__*__get_*",
    "mcp__*__search*",
    "mcp__*__list_*",
    "mcp__*__read_*",
]

WEB_TOOLS = ("WebSearch", "WebFetch")

# Never covered by a "yes" to a mere question (confirm_after_question): these
# still need the regular way (call, get blocked, ask, "yes").
AFTER_QUESTION_EXCLUDED = [
    HA + "ha_config_remove_*",
    HA + "ha_config_delete_*",
    HA + "ha_remove_*",
    HA + "ha_delete_*",
    HA + "ha_restart",
    HA + "ha_reload_core",
    "mcp__*__delete_*",
    "mcp__*__remove_*",
]

DEFAULT_APPROVAL_ACTIONS = [
    "lock.*",
    "alarm_control_panel.*",
    HA + "ha_config_remove_*",
    HA + "ha_config_delete_*",
    HA + "ha_remove_*",
    HA + "ha_restart",
]

_PROXIES = {"ha_call_read_tool", "ha_call_write_tool", "ha_call_delete_tool"}

_YES = re.compile(
    r"^\W*(ja|jo|jep|jawohl|klar|gerne|gern|ok|okay|okey|mach|mach das|mach es|machs|"
    r"bitte|einverstanden|bestätigt|bestaetigt|passt|los|go|yes|yep|sure|do it|"
    r"freigegeben|erlaubt|zustimmen|stimmt|genau|richtig|unbedingt|selbstverständlich|"
    r"darfst du|du darfst|darfst|versuch|versuche|versuchs|probier|probiere|probiers|"
    r"nochmal|noch mal|noch einmal|weiter|mach weiter|leg an|leg es an|anlegen|"
    r"ausführen|führ aus|führ es aus|go ahead|try again|please do)\b",
    re.IGNORECASE,
)


# A "no" anywhere in the message wins: "bitte nicht", "ja, nein, doch nicht",
# "stimmt nicht", "ok, stopp". Better to ask once more than to run a change
# the user did not want.
_NO = re.compile(
    r"\b(nein|nee|nö|noe|nicht|nichts|kein|keine|keinen|nie|niemals|stopp?|halt|"
    r"abbrechen|abbruch|warte|moment|doch nicht|lieber nicht|"
    r"no|nope|not|don'?t|do not|never|cancel|wait|hold on)\b",
    re.IGNORECASE,
)


# A clear "no" at the start cancels waiting confirmations. A "nicht" somewhere
# in a longer message is not enough for that; such a message is just no "yes".
_CANCEL = re.compile(
    r"^\W*(nein|nee|nö|noe|stopp?|halt|abbrechen|abbruch|lass das|lass es|lieber nicht|"
    r"doch nicht|auf keinen fall|no|nope|cancel|stop|don'?t|never mind)\b",
    re.IGNORECASE,
)


def is_affirmative(text: str, extra_words: list[str] | None = None) -> bool:
    """The message agrees: it starts with a "yes" (built-in or ``extra_words``)
    and contains no "no"."""
    text = (text or "").strip()
    if _NO.search(text):
        return False
    if _YES.match(text):
        return True
    low = text.lower().lstrip(" \t\"'„“-–—.,!:;")
    return any(
        w.strip() and re.match(re.escape(w.strip().lower()) + r"(\W|$)", low)
        for w in extra_words or []
    )


def is_cancel(text: str) -> bool:
    return bool(_CANCEL.match(text or ""))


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


def call_action(args: dict[str, Any]) -> str:
    """The ``action`` (or ``mode``) argument of a call, "" if there is none."""
    for key in ("action", "mode"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def exempt(patterns: list[str], tool_name: str, args: dict[str, Any]) -> bool:
    """True if ``tool:action`` matches one of the patterns (no confirmation)."""
    key = f"{tool_name}:{call_action(args)}"
    return any(fnmatch.fnmatchcase(key, p) for p in patterns if ":" in p)


def read_only(tool_name: str, args: dict[str, Any], exempt_patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(tool_name, p) for p in READ_ONLY_TOOLS) or exempt(
        exempt_patterns, tool_name, args
    )


def normalize_domain(value: str) -> str:
    """'https://www.example.com:443/docs' or '*.example.com' -> 'www.example.com' / 'example.com'."""
    from urllib.parse import urlparse

    text = str(value or "").strip().lower()
    if "://" in text:
        text = urlparse(text).hostname or ""
    text = text.split("/", 1)[0].split(":", 1)[0]
    while text.startswith("*.") or text.startswith("."):
        text = text[2:] if text.startswith("*.") else text[1:]
    return text.rstrip(".")


def domain_allowed(url: str, domains: list[str]) -> bool:
    """True if the URL's host is one of the domains or below one. Empty list = any."""
    if not domains:
        return True
    from urllib.parse import urlparse

    host = (urlparse(url).hostname or "").lower().rstrip(".")
    for domain in (normalize_domain(d) for d in domains):
        if domain and (host == domain or host.endswith("." + domain)):
            return True
    return False


def call_key(tool_name: str, args: dict[str, Any]) -> str:
    """One exact call (tool and arguments), for confirmations after web content."""
    digest = hashlib.sha256(
        json.dumps(args, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()[:16]
    return f"{tool_name}#{digest}"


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


def _empty_state() -> dict[str, Any]:
    return {"tools": {}, "asked": 0.0, "web": 0.0}


def load_pending(path: Path) -> dict[str, Any]:
    """State of a conversation: ``tools`` {name or call key: blocked at},
    ``asked`` (time of the last answer that ended with a question, or 0),
    ``web`` (time Claude first read web content in this conversation, or 0).
    An unreadable file counts as "web content seen", so the web guard stays on."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not an object")
        tools = data.get("tools") or {}
        if isinstance(tools, list):  # format of 0.3.0 and older
            tools = {str(t): 0.0 for t in tools}
        return {
            "tools": {str(k): float(v or 0) for k, v in tools.items()},
            "asked": float(data.get("asked") or 0),
            "web": float(data.get("web") or 0),
        }
    except FileNotFoundError:
        return _empty_state()
    except (OSError, ValueError, TypeError, AttributeError):
        return {**_empty_state(), "web": time.time()}


def save_pending(path: Path, state: dict[str, Any]) -> None:
    """Write atomically: readers never see a half-written file."""
    if not state.get("tools") and not state.get("asked") and not state.get("web"):
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    os.replace(tmp, path)


@contextmanager
def _locked(path: Path):
    """Serialize read-modify-write of one conversation's state (hook processes
    can run in parallel with each other and with the server)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import fcntl
    except ImportError:  # not on Linux: no lock, atomic writes still apply
        yield
        return
    with open(path.with_name(path.name + ".lock"), "a", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def cleanup_pending(directory: Path, max_age_days: float = 2) -> int:
    """Remove state files of old conversations. Returns how many were removed."""
    if not directory.exists():
        return 0
    limit = time.time() - max_age_days * 86400
    removed = 0
    for file in directory.iterdir():
        try:
            if file.stat().st_mtime < limit:
                file.unlink()
                removed += file.suffix == ".json"
        except OSError:
            continue
    return removed


def add_pending(path: Path, tool_name: str) -> None:
    """Remember a blocked tool or call key (called by the hook)."""
    with _locked(path):
        state = load_pending(path)
        state["tools"].setdefault(tool_name, time.time())
        save_pending(path, state)


def mark_web(path: Path) -> None:
    """Remember that the conversation now contains web content (called by the hook)."""
    with _locked(path):
        state = load_pending(path)
        if not state["web"]:
            state["web"] = time.time()
            save_pending(path, state)


def resolve_pending(
    path: Path,
    text: str,
    keep_minutes: int,
    after_question: bool,
    extra_words: list[str] | None = None,
) -> tuple[list[str], bool, str]:
    """Decide what the user's message allows. Returns (tools allowed in this
    turn, allow every confirmable tool in this turn, log text)."""
    with _locked(path):
        return _resolve(path, text, keep_minutes, after_question, extra_words)


def _resolve(
    path: Path, text: str, keep_minutes: int, after_question: bool, extra_words: list[str] | None
) -> tuple[list[str], bool, str]:
    now = time.time()
    state = load_pending(path)
    keep = max(0, keep_minutes) * 60
    if keep:
        state["tools"] = {t: ts for t, ts in state["tools"].items() if not ts or now - ts <= keep}
    asked = bool(state["asked"]) and (not keep or now - state["asked"] <= keep)
    state["asked"] = 0.0
    waiting = sorted(state["tools"])
    allowed: list[str] = []
    allow_all = False
    if is_affirmative(text, extra_words):
        if waiting:
            allowed, state["tools"] = waiting, {}
            note = "Bestätigung erteilt für: " + ", ".join(waiting)
        elif asked and after_question:
            allow_all = True
            note = "Bestätigung erteilt (Zustimmung auf Rückfrage)"
        else:
            note = ""
    elif waiting and (is_cancel(text) or not keep):
        state["tools"] = {}
        note = "Bestätigung nicht erteilt für: " + ", ".join(waiting)
    elif waiting:
        note = "Bestätigung steht noch aus für: " + ", ".join(waiting)
    else:
        note = ""
    save_pending(path, state)
    return allowed, allow_all, note


def mark_question(path: Path, answer: str) -> None:
    """Remember that Claude's answer ended with a question."""
    with _locked(path):
        state = load_pending(path)
        state["asked"] = time.time() if answer.rstrip().endswith("?") else 0.0
        save_pending(path, state)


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
