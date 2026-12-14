"""Config flow for Claude Assist."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from homeassistant.helpers.service_info.hassio import HassioServiceInfo

from .api import CannotConnect, ClaudeAssistClient, InvalidAuth
from .const import (
    CONF_API_KEY,
    DEFAULT_EXPOSED_ONLY,
    DEFAULT_HOST,
    DEFAULT_NO_USER_LEVEL,
    DEFAULT_PORT,
    DOMAIN,
    LEVEL_DEFAULT,
    LEVELS,
    OPT_DEVICE_LEVELS,
    OPT_EXPOSED_ONLY,
    OPT_NO_USER_LEVEL,
    OPT_USER_LEVELS,
)
from .permissions import default_level, selectable_users, voice_satellites

TITLE = "Claude Assist"


class ClaudeAssistConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Claude Assist."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Per-user permissions."""
        return ClaudeAssistOptionsFlow()

    def __init__(self) -> None:
        """Initialize the flow."""
        self._discovered: dict[str, Any] | None = None
        self._addon_name = TITLE

    async def _async_validate(self, data: dict[str, Any]) -> str | None:
        """Return an error key, or None if the add-on answers."""
        client = ClaudeAssistClient(
            async_get_clientsession(self.hass),
            data[CONF_HOST],
            data[CONF_PORT],
            data[CONF_API_KEY],
        )
        try:
            await client.health()
        except InvalidAuth:
            return "invalid_auth"
        except CannotConnect:
            return "cannot_connect"
        return None

    async def async_step_hassio(
        self, discovery_info: HassioServiceInfo
    ) -> ConfigFlowResult:
        """Handle discovery by the Claude Assist add-on."""
        config = discovery_info.config
        self._discovered = {
            CONF_HOST: config[CONF_HOST],
            CONF_PORT: int(config[CONF_PORT]),
            CONF_API_KEY: config[CONF_API_KEY],
        }
        self._addon_name = discovery_info.name or TITLE
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured(updates=self._discovered)
        self.context["title_placeholders"] = {"name": self._addon_name}
        return await self.async_step_hassio_confirm()

    async def async_step_hassio_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm the discovered add-on."""
        assert self._discovered is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            if error := await self._async_validate(self._discovered):
                errors["base"] = error
            else:
                return self.async_create_entry(title=TITLE, data=self._discovered)
        return self.async_show_form(
            step_id="hassio_confirm",
            description_placeholders={"addon": self._addon_name},
            errors=errors,
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manual setup."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_HOST] = user_input[CONF_HOST].strip()
            user_input[CONF_API_KEY] = user_input[CONF_API_KEY].strip()
            if error := await self._async_validate(user_input):
                errors["base"] = error
            else:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=TITLE, data=user_input)

        defaults = user_input or {}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_HOST, default=defaults.get(CONF_HOST, DEFAULT_HOST)
                    ): str,
                    vol.Required(
                        CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)
                    ): int,
                    vol.Required(CONF_API_KEY): str,
                }
            ),
            errors=errors,
        )


def _level_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=LEVELS,
            translation_key="level",
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


def _device_level_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[LEVEL_DEFAULT, *LEVELS],
            translation_key="level",
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


class ClaudeAssistOptionsFlow(OptionsFlow):
    """Who may use Claude Assist, and what they may do."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """One dropdown per user, plus the settings for requests without a user."""
        users = selectable_users(await self.hass.auth.async_get_users())

        # The form shows a field per user, labelled with the user's name.
        fields: dict[str, str] = {}  # field label -> user id
        for user in users:
            base = user.name or user.id
            label, n = base, 1
            while label in fields or label in (OPT_NO_USER_LEVEL, OPT_EXPOSED_ONLY):
                n += 1
                label = f"{base} ({n})"
            fields[label] = user.id
        by_id = {user.id: user for user in users}

        # One field per voice satellite, labelled "Satellit: <name>".
        sat_fields: dict[str, str] = {}  # field label -> device id
        for device in voice_satellites(self.hass):
            base = f"Satellit: {device.name_by_user or device.name or device.id}"
            label, n = base, 1
            while label in sat_fields or label in fields:
                n += 1
                label = f"{base} ({n})"
            sat_fields[label] = device.id

        options = dict(self.config_entry.options)
        levels: dict[str, str] = dict(options.get(OPT_USER_LEVELS, {}))
        device_levels: dict[str, str] = dict(options.get(OPT_DEVICE_LEVELS, {}))

        if user_input is not None:
            new_levels = {
                user_id: user_input[label]
                for label, user_id in fields.items()
                if user_input.get(label) in LEVELS
            }
            # Keep settings of users that are currently inactive.
            for user_id, level in levels.items():
                new_levels.setdefault(user_id, level)
            new_device_levels = {
                device_id: user_input[label]
                for label, device_id in sat_fields.items()
                if user_input.get(label) in LEVELS
            }
            # Keep settings of satellites that are currently gone.
            for device_id, level in device_levels.items():
                if device_id not in sat_fields.values():
                    new_device_levels.setdefault(device_id, level)
            return self.async_create_entry(
                data={
                    OPT_USER_LEVELS: new_levels,
                    OPT_DEVICE_LEVELS: new_device_levels,
                    OPT_NO_USER_LEVEL: user_input[OPT_NO_USER_LEVEL],
                    OPT_EXPOSED_ONLY: user_input[OPT_EXPOSED_ONLY],
                }
            )

        schema: dict[Any, Any] = {}
        for label, user_id in fields.items():
            current = levels.get(user_id, default_level(by_id[user_id]))
            schema[vol.Required(label, default=current)] = _level_selector()
        schema[
            vol.Required(
                OPT_NO_USER_LEVEL,
                default=options.get(OPT_NO_USER_LEVEL, DEFAULT_NO_USER_LEVEL),
            )
        ] = _level_selector()
        for label, device_id in sat_fields.items():
            current = device_levels.get(device_id, LEVEL_DEFAULT)
            schema[vol.Required(label, default=current)] = _device_level_selector()
        schema[
            vol.Required(
                OPT_EXPOSED_ONLY,
                default=options.get(OPT_EXPOSED_ONLY, DEFAULT_EXPOSED_ONLY),
            )
        ] = bool
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema))
