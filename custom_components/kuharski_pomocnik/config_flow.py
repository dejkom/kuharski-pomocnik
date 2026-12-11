"""Config flow for Kuharski pomočnik."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_AI_TASK,
    CONF_AUTO_TRANSLATE,
    CONF_NOTIFY_SATELLITE,
    CONF_PIPELINES,
    CONF_RECIPE_SOURCES,
    CONF_TODO_ENTITY,
    DEFAULT_RECIPE_SOURCES,
    DOMAIN,
)


def _get_pipeline_options(hass: HomeAssistant) -> list[SelectOptionDict]:
    """Return Assist pipelines as selector options."""
    try:
        from homeassistant.components import assist_pipeline

        pipelines = list(assist_pipeline.async_get_pipelines(hass))
        return [
            SelectOptionDict(
                value=p.id,
                label=f"{p.name} ({getattr(p, 'language', '?')})",
            )
            for p in pipelines
        ]
    except Exception:  # noqa: BLE001
        return []


def _build_schema(
    hass: HomeAssistant, defaults: dict[str, Any] | None = None
) -> vol.Schema:
    defaults = defaults or {}
    pipeline_opts = _get_pipeline_options(hass)
    fields: dict[Any, Any] = {
        vol.Optional(
            CONF_NOTIFY_SATELLITE,
            description={"suggested_value": defaults.get(CONF_NOTIFY_SATELLITE)},
        ): EntitySelector(EntitySelectorConfig(domain="assist_satellite")),
        vol.Optional(
            CONF_TODO_ENTITY,
            description={"suggested_value": defaults.get(CONF_TODO_ENTITY)},
        ): EntitySelector(EntitySelectorConfig(domain="todo")),
    }
    if pipeline_opts:
        fields[
            vol.Optional(
                CONF_PIPELINES,
                default=defaults.get(CONF_PIPELINES, []),
            )
        ] = SelectSelector(
            SelectSelectorConfig(
                options=pipeline_opts,
                multiple=True,
                mode=SelectSelectorMode.DROPDOWN,
            )
        )
    fields[
        vol.Optional(
            CONF_AI_TASK,
            description={"suggested_value": defaults.get(CONF_AI_TASK)},
        )
    ] = EntitySelector(EntitySelectorConfig(domain="ai_task"))
    fields[
        vol.Optional(
            CONF_AUTO_TRANSLATE,
            default=bool(defaults.get(CONF_AUTO_TRANSLATE, False)),
        )
    ] = BooleanSelector()
    fields[
        vol.Optional(
            CONF_RECIPE_SOURCES,
            default=defaults.get(CONF_RECIPE_SOURCES, DEFAULT_RECIPE_SOURCES),
        )
    ] = SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value="okusno", label="Okusno.je (SL)"),
                SelectOptionDict(value="domacica", label="Domaćica (HR)"),
                SelectOptionDict(value="pequerecetas", label="Pequerecetas (ES)"),
                SelectOptionDict(value="seriouseats", label="Serious Eats (EN)"),
                SelectOptionDict(value="allrecipes", label="Allrecipes (EN)"),
            ],
            multiple=True,
            mode=SelectSelectorMode.DROPDOWN,
        )
    )
    return vol.Schema(fields)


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

        return self.async_show_form(
            step_id="user", data_schema=_build_schema(self.hass)
        )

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
        """Show options menu: Settings or Import Recipe from URL."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["settings", "import_url"],
        )

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage integration settings."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        defaults = {**self._entry.data, **self._entry.options}
        return self.async_show_form(
            step_id="settings", data_schema=_build_schema(self.hass, defaults)
        )

    async def async_step_import_url(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Import a recipe from any schema.org/Recipe URL."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = (user_input.get("url") or "").strip()
            save_to_cookbook = bool(user_input.get("save_to_cookbook", True))
            manager = self.hass.data.get(DOMAIN, {}).get(self._entry.entry_id)
            if not manager:
                errors["base"] = "import_failed"
            else:
                try:
                    await manager.async_load_recipe(url, save_to_cookbook=save_to_cookbook)
                    return self.async_abort(reason="import_success")
                except Exception:  # noqa: BLE001
                    errors["base"] = "import_failed"

        schema = vol.Schema(
            {
                vol.Required("url"): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.URL)
                ),
                vol.Optional("save_to_cookbook", default=True): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="import_url", data_schema=schema, errors=errors
        )
