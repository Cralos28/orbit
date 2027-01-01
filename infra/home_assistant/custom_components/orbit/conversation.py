"""Orbit, as an agent that Assist can talk to."""

from typing import Literal

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_TOKEN, CONF_URL, MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import intent
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import api

OFF = "Não consigo falar com o Orbit. Confirma que ele está a correr."
REFUSED = "O Orbit recusou o token. Remove a integração e adiciona-a outra vez com o token certo."


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([OrbitAgent(entry)])


class OrbitAgent(conversation.ConversationEntity):
    """Sends each message to Orbit. Memories, tools and history stay there."""

    _attr_name = "Orbit"

    def __init__(self, entry: ConfigEntry) -> None:
        self._url, self._token = entry.data[CONF_URL], entry.data[CONF_TOKEN]
        self._attr_unique_id = entry.entry_id

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        return MATCH_ALL  # It always answers in Portuguese.

    async def _async_handle_message(
        self, user_input: conversation.ConversationInput, chat_log: conversation.ChatLog
    ) -> conversation.ConversationResult:
        response = intent.IntentResponse(language=user_input.language)
        asks = False
        try:
            answer, asks = await api.ask(
                self.hass, self._url, self._token, user_input.text, chat_log.conversation_id
            )
            response.async_set_speech(answer)
        except (api.Refused, api.Unavailable) as error:
            answer = REFUSED if isinstance(error, api.Refused) else OFF
            response.async_set_error(intent.IntentResponseErrorCode.FAILED_TO_HANDLE, answer)
        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id=user_input.agent_id, content=answer)
        )
        return conversation.ConversationResult(
            response=response, conversation_id=chat_log.conversation_id, continue_conversation=asks
        )
