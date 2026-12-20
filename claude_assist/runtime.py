"""Where Claude Assist runs: as a Home Assistant add-on or as a standalone container.

Add-on (Supervisor): options come from ``/data/options.json`` (written by the
Supervisor from the add-on configuration) and Home Assistant is reached
through the Supervisor proxy with ``SUPERVISOR_TOKEN``.

Standalone (Docker / Docker Compose next to a Home Assistant container):
options come from ``/data/config.yaml`` plus a few environment variables, and
Home Assistant is reached at ``HA_URL`` with a long-lived access token
(``HA_TOKEN``).
"""

from __future__ import annotations

import difflib
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger("claude_assist")

DATA = Path(os.environ.get("CLAUDE_ASSIST_DATA", "/data"))
OPTIONS_FILE = DATA / "options.json"
CONFIG_FILE = Path(os.environ.get("CLAUDE_ASSIST_CONFIG", str(DATA / "config.yaml")))

SUPERVISOR_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
STANDALONE = not SUPERVISOR_TOKEN

# Defaults of the add-on configuration (config.yaml of the add-on).
DEFAULTS: dict[str, Any] = {
    "claude_code_oauth_token": "",
    "model": "sonnet",
    "timeout": 240,
    "extra_instructions": "",
    "extra_mcp_servers": [],
    "confirm_changes": True,
    "confirm_tools": [],
    "confirm_exempt": [],
    "confirm_keep_minutes": 15,
    "confirm_after_question": True,
    "confirm_words": [],
    "approval_notify": [],
    "approval_scope": "satellite",
    "approval_actions": [],
    "approval_timeout": 60,
    "web_access": "off",
    "web_min_level": "admin",
    "web_fetch_domains": [],
    "web_guard": True,
}

# Standalone: every option can also be set as CLAUDE_ASSIST_<OPTION> (for
# example CLAUDE_ASSIST_CONFIRM_KEEP_MINUTES=15). Variables win over config.yaml.
ENV_PREFIX = "CLAUDE_ASSIST_"
ENV_ALIASES = {"CLAUDE_CODE_OAUTH_TOKEN": "claude_code_oauth_token"}
# CLAUDE_ASSIST_* variables that are not options.
_ENV_RESERVED = {"DATA", "CONFIG", "HOST", "API_KEY", "HA_TOKEN", "WS_URL", "POLICY", "VERSION"}


def env_name(option: str) -> str:
    return ENV_PREFIX + option.upper()

CONFIG_TEMPLATE = """\
# Claude Assist settings (standalone container)
# --------------------------------------------
# Same options as the Home Assistant add-on. Every key is optional; a key that
# is left out keeps the default shown here. Secrets belong in .env and are
# referenced as ${NAME}. Restart the container after a change:
#   docker compose restart claude-assist
# Check the file without starting the service:
#   docker compose run --rm claude-assist check

# Claude model: sonnet (balanced), opus (most thorough, slower), haiku (fastest)
model: sonnet

# Seconds Claude may take for one answer (30-600)
timeout: 240

# Extra instructions added to Claude's system prompt, e.g. house rules
extra_instructions: ""

# Additional MCP servers over HTTP (e.g. Trilium as a long-term memory).
#   name       lowercase letters, digits, - and _
#   url        the server's MCP endpoint
#   min_level  lowest permission level that may use it:
#              read, control, edit or admin (default admin = full access only)
# Sign-in, whatever the server expects (or nothing):
#   token                        -> Authorization: Bearer <token>
#   username + password          -> Authorization: Basic (user name/password)
#   header_name + header_value   -> one custom header, e.g. X-API-Key
#   headers                      -> any number of headers, "Name: value"
extra_mcp_servers: []
#  - name: trilium
#    url: https://notes.example.com/mcp
#    token: ${TRILIUM_TOKEN}
#    min_level: admin
#  - name: wiki
#    url: https://wiki.example.com/mcp
#    username: claude
#    password: ${WIKI_PASSWORD}
#  - name: tickets
#    url: https://tickets.example.com/mcp
#    headers:
#      X-API-Key: ${TICKETS_KEY}
#      X-Tenant: haus9

# Confirmation in the chat: configuration changes (automations, dashboards,
# helpers, restart ...) and changing or deleting existing notes only run after
# the user agrees in the chat.
confirm_changes: true
# Tools that need this confirmation. Empty = built-in default list.
# Tool names, * as wildcard, e.g. mcp__home-assistant__ha_config_set_*
confirm_tools: []
# Calls that never need it, as tool:action. Empty = built-in default list
# (read-only actions such as list, get, view of the ha_manage_* tools).
# Example: [mcp__home-assistant__ha_manage_pipeline:get]
confirm_exempt: []
# Minutes a blocked change waits for "yes". Questions in between don't cancel
# it, a clear "no" does. 0 = only the very next message counts.
confirm_keep_minutes: 15
# A "yes" to a question Claude asked allows changes in that turn, even if
# Claude hadn't tried them yet (not deleting, removing or restarting).
confirm_after_question: true
# More words or phrases that count as "yes" at the start of a message.
# Example: [gemacht, sicher]
confirm_words: []

# Approval on the phone: sensitive actions send a notification with
# Allow / Deny to these notify services of the Home Assistant companion app.
# Empty = no phone approval. Example: [notify.mobile_app_my_phone]
approval_notify: []
# When to ask: satellite (only requests from voice satellites), always, never
approval_scope: satellite
# Actions that need approval. Empty = default list (locks, alarm, deleting,
# restart). Actions like lock.* or alarm_control_panel.alarm_disarm, or tool names.
approval_actions: []
# Seconds to wait for "Allow" (15-300). No answer counts as denied.
approval_timeout: 60

# Web access: off, search (Claude may search the web) or search_fetch (search
# and open web pages). Web content can try to manipulate Claude, see the docs.
web_access: "off"
# Lowest permission level with web access: read, control, edit, admin
web_min_level: admin
# Only with search_fetch: domains whose pages Claude may open (and their
# subdomains). Empty = any. Example: [home-assistant.io, github.com]
web_fetch_domains: []
# After web content in a conversation, every action that changes or switches
# something needs a "yes" in the chat for that exact call; phone approvals
# apply to chat too.
web_guard: true
"""

_ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def where() -> str:
    """Short German phrase for messages: where the user changes settings."""
    return "im Container (Compose-Datei, .env oder config.yaml)" if STANDALONE else "in der Konfiguration des Add-ons"


def log_hint() -> str:
    return "im Log des Containers" if STANDALONE else "im Log des Add-ons"


def _expand(value: Any) -> Any:
    """Replace ${VAR} in strings with environment variables (secrets stay in .env)."""
    if isinstance(value, str):

        def env(m: re.Match) -> str:
            if m.group(1) not in os.environ:
                _missing_env.add(m.group(1))
            return os.environ.get(m.group(1), "")

        return _ENV_REF.sub(env, value)
    if isinstance(value, list):
        return [_expand(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    return value


# Problems found in the standalone configuration, for the start banner and `check`.
ISSUES: list[str] = []
# File the standalone settings came from (for the start banner and `check`).
SOURCE: Path = CONFIG_FILE
# Options set by environment variables: option -> variable name.
ENV_SOURCES: dict[str, str] = {}


def _issue(message: str) -> None:
    ISSUES.append(message)
    _LOGGER.warning("Konfiguration: %s", message)


def _suggest(key: str, known: list[str]) -> str:
    match = difflib.get_close_matches(key, known, n=1, cutoff=0.6)
    return f", meintest du '{match[0]}'?" if match else ""


_TRUE = {"1", "true", "yes", "y", "on", "ja", "j", "an"}
_FALSE = {"0", "false", "no", "n", "off", "nein", "aus"}


def _to_bool(value: Any) -> bool | None:
    """True/False for a real bool or a yes/no word ("false" in quotes is False), else None."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    text = str(value).strip().lower()
    return True if text in _TRUE else False if text in _FALSE else None


def _clean(options: dict[str, Any]) -> dict[str, Any]:
    """Validate standalone options (the Supervisor validates add-on options)."""
    known = list(DEFAULTS)
    for key in options:
        if key not in DEFAULTS:
            _issue(f"Unbekannte Option '{key}' wird ignoriert{_suggest(key, known)}")
    out = {**DEFAULTS, **{k: v for k, v in options.items() if k in DEFAULTS and v is not None}}
    if out["model"] not in ("sonnet", "opus", "haiku"):
        _issue(f"model '{out['model']}' gibt es nicht (sonnet, opus oder haiku), nehme sonnet")
        out["model"] = "sonnet"
    for key, lo, hi in (("timeout", 30, 600), ("approval_timeout", 15, 300), ("confirm_keep_minutes", 0, 1440)):
        try:
            value = int(out[key])
        except (TypeError, ValueError):
            _issue(f"{key} muss eine Zahl sein ({lo}-{hi}), nehme {DEFAULTS[key]}")
            out[key] = DEFAULTS[key]
            continue
        if not lo <= value <= hi:
            _issue(f"{key} {value} liegt außerhalb von {lo}-{hi}, nehme {min(hi, max(lo, value))}")
        out[key] = min(hi, max(lo, value))
    for key in (
        "extra_mcp_servers", "confirm_tools", "confirm_exempt", "confirm_words",
        "approval_notify", "approval_actions", "web_fetch_domains",
    ):
        if isinstance(out[key], str):
            out[key] = [out[key]] if out[key].strip() else []
        if not isinstance(out[key], list):
            _issue(f"{key} muss eine Liste sein, wird ignoriert")
            out[key] = []
    if out["approval_scope"] not in ("satellite", "always", "never"):
        _issue(f"approval_scope '{out['approval_scope']}' gibt es nicht (satellite, always, never), nehme satellite")
        out["approval_scope"] = "satellite"
    for notify in out["approval_notify"]:
        if not str(notify).startswith("notify."):
            _issue(f"approval_notify '{notify}' sollte mit 'notify.' beginnen, z. B. notify.mobile_app_mein_handy")
    # YAML reads 12345 or true as numbers/booleans; options are text, as from the Supervisor.
    # YAML reads "off" without quotes as false.
    if out["web_access"] is False:
        out["web_access"] = "off"
    for key in ("model", "extra_instructions", "approval_scope", "web_access", "web_min_level"):
        if out[key] is not None and not isinstance(out[key], str):
            out[key] = str(out[key])
    for key in ("confirm_tools", "confirm_exempt", "confirm_words", "approval_notify", "approval_actions", "web_fetch_domains"):
        out[key] = [str(v) for v in out[key] if v is not None]
    if out["web_access"] not in ("off", "search", "search_fetch"):
        _issue(f"web_access '{out['web_access']}' gibt es nicht (off, search, search_fetch), nehme off")
        out["web_access"] = "off"
    if out["web_min_level"] not in ("read", "control", "edit", "admin"):
        _issue(f"web_min_level '{out['web_min_level']}' gibt es nicht (read, control, edit, admin), nehme admin")
        out["web_min_level"] = "admin"
    from gate import normalize_domain

    domains = []
    for domain in out["web_fetch_domains"]:
        clean = normalize_domain(domain)
        if clean != domain.strip():
            _issue(f"web_fetch_domains '{domain}': nur die Domain angeben, verwende '{clean}'")
        if clean:
            domains.append(clean)
    out["web_fetch_domains"] = domains
    for pattern in out["confirm_exempt"]:
        if ":" not in pattern:
            _issue(f"confirm_exempt '{pattern}' braucht die Form werkzeug:aktion, z. B. mcp__home-assistant__ha_manage_pipeline:get")
    for server in out["extra_mcp_servers"]:
        if isinstance(server, dict):
            for key, value in list(server.items()):
                if key == "headers" and isinstance(value, dict):
                    server[key] = {str(k): "" if v is None else str(v) for k, v in value.items()}
                elif key == "headers" and isinstance(value, list):
                    server[key] = [str(v) for v in value]
                elif value is not None and not isinstance(value, (str, dict, list)):
                    server[key] = str(value)
    server_keys = ["name", "url", "token", "username", "password", "header_name", "header_value", "headers", "min_level"]
    for i, server in enumerate(out["extra_mcp_servers"], 1):
        if not isinstance(server, dict):
            _issue(f"extra_mcp_servers Eintrag {i} muss name/url/... enthalten")
            continue
        for key in server:
            if key not in server_keys:
                _issue(f"extra_mcp_servers Eintrag {i}: unbekannter Schlüssel '{key}'{_suggest(key, server_keys)}")
        if not server.get("name") or not server.get("url"):
            _issue(f"extra_mcp_servers Eintrag {i}: name und url sind Pflicht")
        for first, second in (("username", "password"), ("header_name", "header_value")):
            if bool(server.get(first)) != bool(server.get(second)) and server.get(second) != "":
                _issue(f"extra_mcp_servers Eintrag {i}: {first} und {second} gehören zusammen")
        for key in ("token", "password", "header_value"):
            if server.get(key) == "":
                _issue(f"extra_mcp_servers Eintrag {i}: {key} ist leer (fehlt die Variable in .env?)")
    for match in _missing_env:
        _issue(f"Umgebungsvariable {match} ist nicht gesetzt (in .env eintragen)")
    for key in ("confirm_changes", "confirm_after_question", "web_guard"):
        value = _to_bool(out[key])
        if value is None:
            _issue(f"{key} '{out[key]}' ist kein Ja/Nein-Wert (true/false), nehme {str(DEFAULTS[key]).lower()}")
            value = DEFAULTS[key]
        out[key] = value
    return out


_missing_env: set[str] = set()




def _env_value(option: str, name: str, raw: str) -> tuple[bool, Any]:
    """Convert an environment variable to the option's type. (ok, value)."""
    default = DEFAULTS[option]
    text = raw.strip()
    if isinstance(default, bool):
        value = _to_bool(text)
        if value is not None:
            return True, value
        _issue(f"{name}='{text}' ist kein Ja/Nein-Wert (true/false, 1/0, ja/nein), wird ignoriert")
        return False, None
    if isinstance(default, list):
        if option == "extra_mcp_servers" or text.startswith("["):
            import yaml

            try:
                value = yaml.safe_load(text)
            except yaml.YAMLError as err:
                _issue(f"{name} ist kein gültiges YAML/JSON ({err}), wird ignoriert")
                return False, None
            if not isinstance(value, list):
                _issue(f"{name} muss eine Liste sein (YAML '- name: …' oder JSON '[…]'), wird ignoriert")
                return False, None
            return True, _expand(value)
        return True, [part.strip() for part in re.split(r"[,\n]", text) if part.strip()]
    return True, _expand(text)


def _apply_env(options: dict[str, Any]) -> None:
    """Options from CLAUDE_ASSIST_<OPTION> (and CLAUDE_CODE_OAUTH_TOKEN)."""
    ENV_SOURCES.clear()
    names = {env_name(o): o for o in DEFAULTS} | ENV_ALIASES
    for name, option in names.items():
        raw = os.environ.get(name)
        if raw is None or raw.strip() == "":
            continue
        ok, value = _env_value(option, name, raw)
        if ok:
            options[option] = value
            ENV_SOURCES[option] = name
    known = [env_name(o) for o in DEFAULTS]
    for name in os.environ:
        if name.startswith(ENV_PREFIX) and name not in names and name[len(ENV_PREFIX):] not in _ENV_RESERVED:
            _issue(f"Unbekannte Variable {name} wird ignoriert{_suggest(name, known)}")


def env_options_set() -> bool:
    """True if at least one option comes from an environment variable."""
    return any(os.environ.get(env_name(o), "").strip() for o in DEFAULTS)


def source_text() -> str:
    """Where the standalone settings came from, for the banner and `check`."""
    parts = []
    if SOURCE.exists():
        parts.append(str(SOURCE) + (" (vom Add-on übernommen)" if SOURCE == OPTIONS_FILE else ""))
    if ENV_SOURCES:
        parts.append("Variablen " + ", ".join(sorted(ENV_SOURCES.values())))
    return " + ".join(parts) if parts else "Standardwerte"


def write_template() -> bool:
    """Standalone first start: write a commented config.yaml. True if written.
    Not when the options come from environment variables (compose file)."""
    if not STANDALONE or CONFIG_FILE.exists() or OPTIONS_FILE.exists() or env_options_set():
        return False
    try:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(CONFIG_TEMPLATE, encoding="utf-8")
    except OSError as err:
        _LOGGER.warning("Konnte %s nicht anlegen: %s", CONFIG_FILE, err)
        return False
    _LOGGER.info("Vorlage %s angelegt (mit Erklärungen zu allen Optionen)", CONFIG_FILE)
    return True


def load_options() -> dict[str, Any]:
    """Options for this run, from the add-on or from the standalone configuration."""
    if not STANDALONE:
        try:
            return json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
    global SOURCE
    options: dict[str, Any] = {}
    ISSUES.clear()
    _missing_env.clear()
    SOURCE = OPTIONS_FILE if OPTIONS_FILE.exists() and not CONFIG_FILE.exists() else CONFIG_FILE
    if OPTIONS_FILE.exists() and CONFIG_FILE.exists():
        _LOGGER.warning(
            "%s (vom Add-on) wird ignoriert, die Einstellungen kommen aus %s", OPTIONS_FILE, CONFIG_FILE
        )
    elif OPTIONS_FILE.exists():
        # Data copied over from the add-on: take its settings as the starting point,
        # but still apply .env and the checks like for config.yaml.
        try:
            options = json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            raise SystemExit(f"{OPTIONS_FILE} ist nicht lesbar: {err}") from err
        _LOGGER.warning(
            "Einstellungen aus %s (vom Add-on übernommen). Für Änderungen %s anlegen "
            "(Vorlage: standalone/config.example.yaml); dann wird options.json ignoriert.",
            OPTIONS_FILE,
            CONFIG_FILE,
        )
    else:
        write_template()
    if CONFIG_FILE.exists():
        import yaml  # only needed standalone

        try:
            loaded = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as err:
            raise SystemExit(
                f"{CONFIG_FILE} ist kein gültiges YAML (oft falsche Einrückung oder Tabs): {err}"
            ) from err
        if not isinstance(loaded, dict):
            raise SystemExit(f"{CONFIG_FILE} muss aus Zeilen 'option: wert' bestehen")
        options = _expand(loaded)
        _LOGGER.info("Konfiguration aus %s geladen", CONFIG_FILE)
    elif not OPTIONS_FILE.exists():
        _LOGGER.info("Keine %s, nutze Umgebungsvariablen und Standardwerte", CONFIG_FILE)
    _apply_env(options)
    return _clean(options)


def ha_url() -> str:
    """Base URL of the Home Assistant API (without /api)."""
    if not STANDALONE:
        return "http://supervisor/core"
    return (os.environ.get("HA_URL") or "http://homeassistant:8123").rstrip("/")


def ha_token() -> str:
    return SUPERVISOR_TOKEN or os.environ.get("HA_TOKEN", "")


def ha_websocket_url() -> str:
    if not STANDALONE:
        return "ws://supervisor/core/websocket"
    return re.sub(r"^http", "ws", ha_url()) + "/api/websocket"


def export_for_children() -> None:
    """Hand Home Assistant access to subprocesses (the policy hook runs inside Claude Code)."""
    os.environ["CLAUDE_ASSIST_HA_TOKEN"] = ha_token()
    os.environ.setdefault("CLAUDE_ASSIST_WS_URL", ha_websocket_url())
