"""Ask for the address and the token of Orbit."""

from typing import Any

import probatio

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_TOKEN, CONF_URL
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from . import api
from .const import DEFAULT_URL, DOMAIN


class OrbitConfigFlow(ConfigFlow, domain=DOMAIN):
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        url = DEFAULT_URL
        if user_input is not None:
            url, token = user_input[CONF_URL].strip().rstrip("/"), user_input[CONF_TOKEN].strip()
            try:
                await api.check(self.hass, url, token)
            except api.Refused:
                errors["base"] = "invalid_auth"
            except api.Unavailable:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(title="Orbit", data={CONF_URL: url, CONF_TOKEN: token})
        schema = probatio.Schema(
            {
                probatio.Required(CONF_URL, default=url): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
                probatio.Required(probatio.Secret(CONF_TOKEN)): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)
