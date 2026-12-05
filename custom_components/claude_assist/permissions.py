"""Who may use Claude Assist, and with which permission level."""

from __future__ import annotations

from typing import Any

from homeassistant.auth.models import User
from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import HomeAssistant, callback

from .const import (
    DEFAULT_EXPOSED_ONLY,
    DEFAULT_NO_USER_LEVEL,
    LEVEL_ADMIN,
    LEVEL_CONTROL,
    LEVEL_NONE,
    LEVELS,
    OPT_EXPOSED_ONLY,
    OPT_NO_USER_LEVEL,
    OPT_USER_LEVELS,
)


def default_level(user: User) -> str:
    """Level for a user nobody has configured yet."""
    return LEVEL_ADMIN if user.is_admin else LEVEL_NONE


def level_for(options: dict[str, Any], user: User | None) -> str:
    """Return the permission level of a user (None: no signed-in user)."""
    if user is None:
        level = options.get(OPT_NO_USER_LEVEL, DEFAULT_NO_USER_LEVEL)
    else:
        level = options.get(OPT_USER_LEVELS, {}).get(user.id, default_level(user))
    return level if level in LEVELS else LEVEL_NONE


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

