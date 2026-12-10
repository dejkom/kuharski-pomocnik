"""Config flow for Kuharski pomočnik."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from .const import CONF_NOTIFY_SATELLITE, CONF_TODO_ENTITY, DOMAIN


def _build_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Optional(
                CONF_NOTIFY_SATELLITE,
                description={"suggested_value": defaults.get(CONF_NOTIFY_SATELLITE)},
            ): EntitySelector(EntitySelectorConfig(domain="assist_satellite")),
            vol.Optional(
                CONF_TODO_ENTITY,
                description={"suggested_value": defaults.get(CONF_TODO_ENTITY)},
            ): EntitySelector(EntitySelectorConfig(domain="todo")),
        }
    )


class KuharskiConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Kuharski pomočnik."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        if user_input is not None:
            return self.async_create_entry(title="Kuharski pomočnik", data=user_input)

        return self.async_show_form(step_id="user", data_schema=_build_schema())

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return KuharskiOptionsFlow(config_entry)


class KuharskiOptionsFlow(OptionsFlow):
    """Handle options flow for Kuharski pomočnik."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        defaults = {**self._entry.data, **self._entry.options}
        return self.async_show_form(step_id="init", data_schema=_build_schema(defaults))
