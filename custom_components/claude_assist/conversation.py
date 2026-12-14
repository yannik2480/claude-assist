"""Conversation agent that forwards Assist messages to Claude Code."""

from __future__ import annotations

from typing import Literal

from homeassistant.components import conversation
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import intent
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ClaudeAssistConfigEntry
from .api import ClaudeAssistError
from .const import DOMAIN, LEVEL_NONE
from .permissions import level_for, permission_payload, satellite_context, satellite_name


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ClaudeAssistConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Claude Assist conversation entity."""
    async_add_entities([ClaudeAssistEntity(entry)])


class ClaudeAssistEntity(conversation.ConversationEntity):
    """Claude Code as an Assist conversation agent."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_supports_streaming = False
    # Claude controls the home through ha-mcp; this also offers "prefer
    # handling commands locally" in the Assist pipeline settings.
    _attr_supported_features = conversation.ConversationEntityFeature.CONTROL

    def __init__(self, entry: ClaudeAssistConfigEntry) -> None:
        """Initialize the agent."""
        self._entry = entry
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Claude Assist",
            manufacturer="Anthropic",
            model="Claude Code",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        """Claude understands any language."""
        return MATCH_ALL

    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        """Send the message to the add-on and return Claude's answer."""
        # Who may use Claude, and how much, is set per user in the options
        # (Settings → Devices & services → Claude Assist → Configure).
        user = None
        if user_input.context.user_id:
            user = await self.hass.auth.async_get_user(user_input.context.user_id)
        options = dict(self._entry.options)
        device_id = None if user else getattr(user_input, "device_id", None)
        level = level_for(options, user, device_id)
        if level == LEVEL_NONE:
            return self._error(
                user_input,
                chat_log,
                "Du hast keinen Zugriff auf Claude Assist. Ein Administrator kann ihn "
                "in der Integration Claude Assist unter Konfigurieren freigeben.",
            )

        payload = {
            "text": user_input.text,
            "conversation_id": chat_log.conversation_id,
            "language": user_input.language,
            "user_name": user.name if user else None,
            "extra_system_prompt": "\n".join(
                part
                for part in (
                    user_input.extra_system_prompt or "",
                    satellite_context(self.hass, device_id),
                )
                if part
            ),
            "permission": permission_payload(self.hass, options, level),
            "satellite": satellite_name(self.hass, device_id),
        }

        try:
            answer = await self._entry.runtime_data.converse(payload)
        except ClaudeAssistError as err:
            return self._error(
                user_input,
                chat_log,
                str(err) or "Claude Assist ist gerade nicht verfügbar.",
            )

        response = intent.IntentResponse(language=user_input.language)

        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id=user_input.agent_id, content=answer)
        )
        response.async_set_speech(answer)
        return conversation.ConversationResult(
            response=response,
            conversation_id=chat_log.conversation_id,
            continue_conversation=chat_log.continue_conversation,
        )

    @staticmethod
    def _error(
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
        message: str,
    ) -> conversation.ConversationResult:
        """Return an error answer that also shows up in the chat."""
        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id=user_input.agent_id, content=message)
        )
        response = intent.IntentResponse(language=user_input.language)
        response.async_set_error(intent.IntentResponseErrorCode.UNKNOWN, message)
        return conversation.ConversationResult(
            response=response, conversation_id=chat_log.conversation_id
        )
