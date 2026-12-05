"""Permission levels for Claude Assist.

The integration decides which level a Home Assistant user has. This module
turns a level into the Home Assistant (ha-mcp) tools Claude may use and checks
every single tool call, including the arguments of service calls, so the
limits hold no matter what the model decides to do.
"""

from __future__ import annotations

import json
from typing import Any

MCP_PREFIX = "mcp__home-assistant__"

LEVELS = ("none", "read", "control", "edit", "admin")

# --- Tools per level -------------------------------------------------------

READ_TOOLS = frozenset(
    {
        "ha_get_state",
        "ha_search",
        "ha_get_overview",
        "ha_list_floors_areas",
        "ha_get_history",
        "ha_get_zone",
        "ha_get_todo",
        "ha_config_get_calendar_events",
        "ha_get_camera_image",
        "ha_get_skill_guide",
        "ha_get_operation_status",
    }
)

CONTROL_TOOLS = READ_TOOLS | {
    "ha_call_service",
    "ha_bulk_control",
    "ha_set_todo_item",
    "ha_remove_todo_item",
}

EDIT_TOOLS = CONTROL_TOOLS | {
    # read configuration
    "ha_config_get_automation",
    "ha_config_get_script",
    "ha_config_get_scene",
    "ha_config_get_dashboard",
    "ha_config_get_label",
    "ha_config_get_category",
    "ha_config_list_groups",
    "ha_config_list_helpers",
    "ha_get_automation_traces",
    "ha_get_device",
    "ha_get_entity",
    "ha_get_integration",
    "ha_get_logs",
    "ha_list_services",
    "ha_eval_template",
    "ha_get_dashboard_screenshot",
    # change configuration
    "ha_config_set_automation",
    "ha_config_set_script",
    "ha_config_set_scene",
    "ha_config_set_dashboard",
    "ha_config_set_helper",
    "ha_config_set_group",
    "ha_config_set_label",
    "ha_config_set_category",
    "ha_config_set_calendar_event",
    "ha_config_remove_automation",
    "ha_config_remove_script",
    "ha_config_remove_scene",
    "ha_config_remove_group",
    "ha_config_remove_label",
    "ha_config_remove_category",
    "ha_config_remove_calendar_event",
    "ha_config_delete_dashboard",
    "ha_set_entity",
    "ha_set_device",
    "ha_set_area_or_floor",
    "ha_remove_area_or_floor",
    "ha_set_zone",
    "ha_remove_zone",
    "ha_manage_blueprints",
    "ha_manage_theme",
    "ha_manage_energy_prefs",
    "ha_reload_core",
    "ha_call_event",
}

LEVEL_TOOLS: dict[str, frozenset[str]] = {
    "none": frozenset(),
    "read": READ_TOOLS,
    "control": frozenset(CONTROL_TOOLS),
    "edit": frozenset(EDIT_TOOLS),
}

# Every ha-mcp 9.4 tool. Used to hide the tools a level may not use; tools a
# newer ha-mcp adds are still denied by check_tool_call for non-admins.
ALL_HA_TOOLS = frozenset(
    """
    ha_bulk_control ha_call_event ha_call_read_tool ha_call_write_tool ha_call_delete_tool
    ha_search_tools ha_call_service ha_config_delete_dashboard
    ha_config_delete_dashboard_resource ha_config_get_automation ha_config_get_calendar_events
    ha_config_get_category ha_config_get_dashboard ha_config_get_label ha_config_get_scene
    ha_config_get_script ha_config_get_yaml ha_config_list_dashboard_resources
    ha_config_list_groups ha_config_list_helpers ha_config_remove_automation
    ha_config_remove_calendar_event ha_config_remove_category ha_config_remove_group
    ha_config_remove_label ha_config_remove_scene ha_config_remove_script
    ha_config_set_automation ha_config_set_calendar_event ha_config_set_category
    ha_config_set_dashboard ha_config_set_dashboard_resource ha_config_set_group
    ha_config_set_helper ha_config_set_label ha_config_set_scene ha_config_set_script
    ha_config_set_yaml ha_delete_file ha_dev_manage_server ha_dev_manage_settings
    ha_eval_template ha_get_app ha_get_automation_traces ha_get_camera_image
    ha_get_dashboard_screenshot ha_get_device ha_get_entity ha_get_hacs_info ha_get_history
    ha_get_integration ha_get_logs ha_get_operation_status ha_get_overview ha_get_skill_guide
    ha_get_state ha_get_system_health ha_get_todo ha_get_zone ha_list_files
    ha_list_floors_areas ha_list_services ha_manage_app ha_manage_backup ha_manage_blueprints
    ha_manage_custom_tool ha_manage_energy_prefs ha_manage_hacs ha_manage_logs
    ha_manage_pipeline ha_manage_radio ha_manage_security_policy ha_manage_theme
    ha_manage_updates ha_read_file ha_reload_core ha_remove_area_or_floor ha_remove_device
    ha_remove_entity ha_remove_helpers_integrations ha_remove_todo_item ha_remove_zone
    ha_report_issue ha_restart ha_search ha_set_area_or_floor ha_set_device ha_set_entity
    ha_set_integration ha_set_todo_item ha_set_zone ha_write_file
    """.split()
)

# --- Service calls ---------------------------------------------------------

_ON_OFF = {"turn_on", "turn_off", "toggle"}

# Level "control": only these services, only on explicitly named entities.
CONTROL_SERVICES: dict[str, set[str]] = {
    "light": _ON_OFF,
    "switch": _ON_OFF,
    "input_boolean": _ON_OFF,
    "siren": _ON_OFF,
    "fan": _ON_OFF
    | {
        "set_percentage",
        "increase_speed",
        "decrease_speed",
        "oscillate",
        "set_direction",
        "set_preset_mode",
    },
    "cover": {
        "open_cover",
        "close_cover",
        "stop_cover",
        "toggle",
        "set_cover_position",
        "open_cover_tilt",
        "close_cover_tilt",
        "stop_cover_tilt",
        "toggle_cover_tilt",
        "set_cover_tilt_position",
    },
    "valve": {"open_valve", "close_valve", "stop_valve", "toggle", "set_valve_position"},
    "climate": _ON_OFF
    | {
        "set_temperature",
        "set_hvac_mode",
        "set_preset_mode",
        "set_fan_mode",
        "set_humidity",
        "set_swing_mode",
    },
    "humidifier": _ON_OFF | {"set_humidity", "set_mode"},
    "water_heater": {"turn_on", "turn_off", "set_temperature", "set_operation_mode"},
    "media_player": _ON_OFF
    | {
        "media_play",
        "media_pause",
        "media_play_pause",
        "media_stop",
        "media_next_track",
        "media_previous_track",
        "volume_set",
        "volume_up",
        "volume_down",
        "volume_mute",
        "select_source",
        "play_media",
        "shuffle_set",
        "repeat_set",
    },
    "vacuum": {"start", "pause", "stop", "return_to_base", "locate", "clean_spot"},
    "lawn_mower": {"start_mowing", "pause", "dock"},
    "lock": {"lock", "unlock", "open"},
    "scene": {"turn_on"},
    "script": {"turn_on", "toggle"},
    "button": {"press"},
    "input_button": {"press"},
    "number": {"set_value"},
    "input_number": {"set_value", "increment", "decrement"},
    "select": {"select_option", "select_next", "select_previous"},
    "input_select": {"select_option", "select_next", "select_previous"},
    "timer": {"start", "pause", "cancel", "finish"},
    "todo": {"add_item", "update_item", "remove_item"},
}
CONTROL_DOMAINS = frozenset(CONTROL_SERVICES)

# Level "edit": every service except these.
EDIT_DENIED_DOMAINS = frozenset(
    {"hassio", "backup", "shell_command", "logger", "hacs", "pyscript", "python_script"}
)
EDIT_DENIED_SERVICES = frozenset(
    {
        ("homeassistant", "restart"),
        ("homeassistant", "stop"),
        ("homeassistant", "set_location"),
        ("recorder", "purge"),
        ("recorder", "purge_entities"),
        ("recorder", "disable"),
        ("recorder", "enable"),
        ("update", "install"),
        ("update", "skip"),
        ("update", "clear_skipped"),
    }
)

_TARGET_KEYS = ("area_id", "device_id", "floor_id", "label_id")

LEVEL_LABELS = {
    "none": "kein Zugriff",
    "read": "nur Fragen stellen (Zustände lesen)",
    "control": "Geräte steuern",
    "edit": "Geräte steuern und Konfiguration bearbeiten",
    "admin": "Vollzugriff",
}


def normalize_level(level: Any) -> str:
    return level if level in LEVELS else "none"


def allowed_tools(level: str) -> list[str]:
    """Value for --allowedTools."""
    if level == "admin":
        return ["mcp__home-assistant"]
    return sorted(MCP_PREFIX + t for t in LEVEL_TOOLS.get(level, ()))


def hidden_tools(level: str) -> list[str]:
    """ha-mcp tools to hide from Claude for this level (--disallowedTools)."""
    if level == "admin":
        return []
    return sorted(MCP_PREFIX + t for t in ALL_HA_TOOLS - LEVEL_TOOLS.get(level, frozenset()))


def describe_level(level: str, exposed_only: bool) -> str:
    """Explain the user's permissions to Claude (for the system prompt)."""
    if level == "read":
        return (
            "Berechtigung des Nutzers: nur Fragen. Du darfst Zustände, Verlauf, Bereiche und "
            "Termine lesen, aber nichts schalten und nichts an der Konfiguration ändern."
        )
    if level == "control":
        scope = (
            "nur Entitäten, die in Home Assistant für Assist freigegeben sind"
            if exposed_only
            else "alle Entitäten"
        )
        return (
            "Berechtigung des Nutzers: Geräte steuern. Du darfst Geräte schalten und einstellen "
            f"(Licht, Schalter, Heizung, Rollos, Medien, Szenen usw.), {scope}, und zwar immer "
            "mit der genauen entity_id, nicht über Bereiche. Du darfst keine Konfiguration "
            "ändern: keine Automationen, Skripte, Szenen, Helfer, Dashboards oder Einstellungen."
        )
    if level == "edit":
        return (
            "Berechtigung des Nutzers: Geräte steuern und Konfiguration bearbeiten "
            "(Automationen, Skripte, Szenen, Helfer, Dashboards, Bereiche, Entitäts-"
            "einstellungen). Nicht erlaubt: Neustart, Add-ons, Backups, Updates, "
            "Integrationen hinzufügen oder entfernen, Geräte oder Entitäten löschen, Dateien."
        )
    return "Berechtigung des Nutzers: Vollzugriff (Administrator)."


# --- Checking a single tool call ------------------------------------------


def _as_obj(value: Any) -> Any:
    """ha-mcp accepts dicts and lists also as JSON strings."""
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in "{[":
            try:
                return json.loads(text)
            except ValueError:
                return value
    return value


def _entity_list(value: Any) -> list[str]:
    value = _as_obj(value)
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, (list, tuple)):
        out: list[str] = []
        for item in value:
            out.extend(_entity_list(item))
        return out
    return [str(value)]


def _check_entities(
    entities: list[str], domains: frozenset[str] | set[str], exposed: set[str] | None
) -> str | None:
    if not entities:
        return "Gib die genaue entity_id an. Bereiche, Etagen oder 'all' sind nicht erlaubt."
    for entity_id in entities:
        if entity_id.lower() in ("all", "none") or "." not in entity_id:
            return f"'{entity_id}' ist kein erlaubtes Ziel. Gib die genaue entity_id an."
        domain = entity_id.split(".", 1)[0]
        if domain not in domains:
            return f"Geräte der Art '{domain}' darf dieser Nutzer nicht steuern ({entity_id})."
        if exposed is not None and entity_id not in exposed:
            return (
                f"{entity_id} ist nicht für Assist freigegeben. Der Nutzer darf nur "
                "freigegebene Entitäten steuern."
            )
    return None


def _check_service_call(level: str, args: dict[str, Any], exposed: set[str] | None) -> str | None:
    if args.get("ws_command"):
        return "Rohe WebSocket-Befehle sind nur mit Vollzugriff erlaubt."
    domain = str(args.get("domain") or "").strip()
    service = str(args.get("service") or "").strip()
    data = _as_obj(args.get("data")) or {}
    if not isinstance(data, dict):
        data = {}

    if level == "edit":
        if domain in EDIT_DENIED_DOMAINS or (domain, service) in EDIT_DENIED_SERVICES:
            return f"Die Aktion {domain}.{service} ist nur mit Vollzugriff erlaubt."
        return None

    # level == "control"
    if service not in CONTROL_SERVICES.get(domain, ()):
        return f"Die Aktion {domain}.{service} ist mit der Berechtigung 'Geräte steuern' nicht erlaubt."
    target = _as_obj(data.get("target"))
    if not isinstance(target, dict):
        target = {}
    for key in _TARGET_KEYS:
        if data.get(key) or target.get(key):
            return "Ziele über Bereiche, Etagen, Geräte oder Labels sind nicht erlaubt. Nenne die entity_id."
    entities = (
        _entity_list(args.get("entity_id"))
        + _entity_list(data.get("entity_id"))
        + _entity_list(target.get("entity_id"))
    )
    return _check_entities(entities, {domain}, exposed)


def _check_bulk(level: str, args: dict[str, Any], exposed: set[str] | None) -> str | None:
    if level == "edit":
        return None
    if _as_obj(args.get("selector")):
        return "Sammelbefehle über Bereiche sind nicht erlaubt. Nenne jede entity_id einzeln."
    operations = _as_obj(args.get("operations")) or []
    if not isinstance(operations, list) or not operations:
        return "Sammelbefehle brauchen eine Liste von Operationen mit entity_id."
    entities: list[str] = []
    for op in operations:
        op = _as_obj(op)
        if not isinstance(op, dict):
            return "Ungültige Operation."
        op_entities = _entity_list(op.get("entity_id"))
        action = str(op.get("action") or args.get("action") or "").strip()
        for entity_id in op_entities:
            domain = entity_id.split(".", 1)[0]
            if action and action not in CONTROL_SERVICES.get(domain, ()):
                return f"Die Aktion {domain}.{action} ist mit der Berechtigung 'Geräte steuern' nicht erlaubt."
        entities.extend(op_entities)
    return _check_entities(entities, CONTROL_DOMAINS, exposed)


def check_tool_call(
    level: str, tool_name: str, tool_input: dict[str, Any], exposed: list[str] | None
) -> str | None:
    """Return None if the call is allowed, otherwise the reason (German)."""
    level = normalize_level(level)
    if not tool_name.startswith(MCP_PREFIX):
        return None  # built-in tools are restricted by Claude Code's own settings
    if level == "admin":
        return None
    tool = tool_name[len(MCP_PREFIX) :]
    if tool not in LEVEL_TOOLS.get(level, ()):
        return f"Das Werkzeug {tool} ist mit der Berechtigung '{LEVEL_LABELS[level]}' nicht erlaubt."

    exposed_set = set(exposed) if exposed is not None else None
    args = tool_input if isinstance(tool_input, dict) else {}

    if tool == "ha_call_service":
        return _check_service_call(level, args, exposed_set)
    if tool == "ha_bulk_control":
        return _check_bulk(level, args, exposed_set)
    if tool in ("ha_set_todo_item", "ha_remove_todo_item") and level == "control":
        return _check_entities(_entity_list(args.get("entity_id")), {"todo"}, exposed_set)
    return None
