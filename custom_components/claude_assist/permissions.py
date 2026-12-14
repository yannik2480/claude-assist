"""Who may use Claude Assist, and with which permission level."""

from __future__ import annotations

from typing import Any

from homeassistant.auth.models import User
from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import (
    DEFAULT_EXPOSED_ONLY,
    DEFAULT_NO_USER_LEVEL,
    LEVEL_ADMIN,
    LEVEL_CONTROL,
    LEVEL_NONE,
    LEVELS,
    OPT_DEVICE_LEVELS,
    OPT_EXPOSED_ONLY,
    OPT_NO_USER_LEVEL,
    OPT_USER_LEVELS,
)


def default_level(user: User) -> str:
    """Level for a user nobody has configured yet."""
    return LEVEL_ADMIN if user.is_admin else LEVEL_NONE


def level_for(
    options: dict[str, Any], user: User | None, device_id: str | None = None
) -> str:
    """Return the permission level of a request.

    A signed-in user gets their own level. Without a user (voice satellites,
    automations) the satellite's own level applies if one is set, otherwise
    the level for requests without a user.
    """
    if user is not None:
        level = options.get(OPT_USER_LEVELS, {}).get(user.id, default_level(user))
    else:
        level = options.get(OPT_DEVICE_LEVELS, {}).get(device_id or "")
        if level not in LEVELS:
            level = options.get(OPT_NO_USER_LEVEL, DEFAULT_NO_USER_LEVEL)
    return level if level in LEVELS else LEVEL_NONE


@callback
def voice_satellites(hass: HomeAssistant) -> list[dr.DeviceEntry]:
    """Devices with an Assist satellite entity, sorted by name."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    device_ids = {
        entry.device_id
        for entry in ent_reg.entities.values()
        if entry.domain == "assist_satellite" and entry.device_id
    }
    devices = [d for d in (dev_reg.async_get(i) for i in device_ids) if d is not None]
    return sorted(devices, key=lambda d: (d.name_by_user or d.name or "").lower())


@callback
def satellite_name(hass: HomeAssistant, device_id: str | None) -> str | None:
    """Name of the voice satellite a request comes from (None: not a satellite)."""
    if not device_id:
        return None
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return None
    return device.name_by_user or device.name or device_id


@callback
def satellite_context(hass: HomeAssistant, device_id: str | None) -> str:
    """Tell Claude which satellite (and room) a spoken request comes from."""
    if not device_id:
        return ""
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return ""
    name = device.name_by_user or device.name or device_id
    text = f"Die Anfrage kommt vom Sprachsatelliten '{name}'"
    if device.area_id:
        from homeassistant.helpers import area_registry as ar

        area = ar.async_get(hass).async_get_area(device.area_id)
        if area is not None:
            text += f" im Bereich '{area.name}' (area_id {area.id})"
    return (
        text
        + ". Bezieht sich der Nutzer auf 'hier' oder nennt keinen Raum, ist dieser Bereich "
        "gemeint. Die Antwort wird vorgelesen: antworte in ein bis zwei kurzen Sätzen, "
        "ohne Listen und ohne Sonderzeichen."
    )


@callback
def exposed_entities(hass: HomeAssistant) -> list[str]:
    """Entities exposed to Assist (Settings → Voice assistants → Expose)."""
    return sorted(
        entity_id
        for entity_id in hass.states.async_entity_ids()
        if async_should_expose(hass, "conversation", entity_id)
    )


@callback
def permission_payload(hass: HomeAssistant, options: dict[str, Any], level: str) -> dict[str, Any]:
    """The permission part of a request to the add-on."""
    payload: dict[str, Any] = {"level": level}
    if level == LEVEL_CONTROL and options.get(OPT_EXPOSED_ONLY, DEFAULT_EXPOSED_ONLY):
        payload["exposed_entities"] = exposed_entities(hass)
    return payload


def selectable_users(users: list[User]) -> list[User]:
    """Real, active people (no system users), sorted by name."""
    return sorted(
        (u for u in users if not u.system_generated and u.is_active),
        key=lambda u: (u.name or "").lower(),
    )

