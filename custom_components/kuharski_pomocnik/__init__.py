"""The Kuharski pomočnik integration."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, llm

from .const import CARD_JS_URL, CARD_URL, DOMAIN
from .coordinator import KuharskiManager
from .llm_api import KuharskiLLMAPI

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR]


def _get_manager(hass: HomeAssistant) -> KuharskiManager:
    """Return the active KuharskiManager instance."""
    entries: dict[str, KuharskiManager] = hass.data.get(DOMAIN, {})
    for manager in entries.values():
        if isinstance(manager, KuharskiManager):
            return manager
    raise HomeAssistantError("Integracija Kuharski pomočnik ni naložena.")


async def _async_register_card(hass: HomeAssistant) -> None:
    """Register the Lovelace custom card JS once."""
    if hass.data.get(f"{DOMAIN}_card_registered"):
        return

    www_path = Path(__file__).parent / "www" / "kuharski-pomocnik-card.js"
    if not www_path.exists():
        _LOGGER.warning("Datoteka kartice ni najdena: %s", www_path)
        return

    try:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, str(www_path), cache_headers=False)]
        )
    except AttributeError:
        hass.http.register_static_path(CARD_URL, str(www_path), cache_headers=False)

    add_extra_js_url(hass, CARD_JS_URL)
    hass.data[f"{DOMAIN}_card_registered"] = True


def _async_register_llm_api(hass: HomeAssistant) -> None:
    """Register the Kuharski pomočnik LLM API once."""
    if hass.data.get(f"{DOMAIN}_llm_registered"):
        return
    try:
        llm.async_register_api(hass, KuharskiLLMAPI(hass))
        hass.data[f"{DOMAIN}_llm_registered"] = True
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Registracija LLM API ni uspela: %s", err)


def _format_step_response(manager: KuharskiManager) -> dict[str, Any]:
    """Build a structured response for the current cooking step."""
    recipe = manager.active_recipe
    if not recipe or not recipe.get("steps"):
        return {"status": "empty", "message": "Trenutno ni izbranega recepta."}
    step_obj = recipe["steps"][manager.current_step]
    return {
        "recipe": recipe["title"],
        "step_number": manager.current_step + 1,
        "total_steps": len(recipe["steps"]),
        "text": step_obj["text"],
        "suggested_timers": step_obj.get("timers", []),
    }


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Kuharski pomočnik from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    manager = KuharskiManager(hass, entry)
    await manager.async_load()
    hass.data[DOMAIN][entry.entry_id] = manager

    await _async_register_card(hass)
    _async_register_llm_api(hass)
    _async_register_ws(hass)
    _async_register_services(hass)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    manager: KuharskiManager | None = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    if manager:
        await manager.async_unload()
    return unload_ok


def _async_register_ws(hass: HomeAssistant) -> None:
    """Register WebSocket commands once."""
    if hass.data.get(f"{DOMAIN}_ws_registered"):
        return
    hass.data[f"{DOMAIN}_ws_registered"] = True

    @websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/get_state"})
    @websocket_api.async_response
    async def ws_get_state(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        connection.send_result(msg["id"], manager.get_full_state())

    @websocket_api.websocket_command(
        {vol.Required("type"): f"{DOMAIN}/search", vol.Required("query"): str}
    )
    @websocket_api.async_response
    async def ws_search(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        try:
            results = await manager.async_search(msg["query"])
            connection.send_result(msg["id"], {"results": results})
        except Exception as err:  # noqa: BLE001
            connection.send_error(msg["id"], "search_failed", str(err))

    @websocket_api.websocket_command(
        {vol.Required("type"): f"{DOMAIN}/search_cocktails", vol.Required("query"): str}
    )
    @websocket_api.async_response
    async def ws_search_cocktails(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        try:
            results = await manager.async_search_cocktails(msg["query"])
            connection.send_result(msg["id"], {"results": results})
        except Exception as err:  # noqa: BLE001
            connection.send_error(msg["id"], "search_failed", str(err))

    @websocket_api.websocket_command(
        {
            vol.Required("type"): f"{DOMAIN}/search_by_ingredients",
            vol.Required("ingredients"): [str],
            vol.Optional("mode", default="food"): str,
        }
    )
    @websocket_api.async_response
    async def ws_search_by_ingredients(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        try:
            results = await manager.async_search_by_ingredients(
                msg["ingredients"], mode=msg.get("mode", "food")
            )
            connection.send_result(msg["id"], {"results": results})
        except Exception as err:  # noqa: BLE001
            connection.send_error(msg["id"], "search_failed", str(err))

    @websocket_api.websocket_command(
        {vol.Required("type"): f"{DOMAIN}/load_recipe", vol.Required("url"): str}
    )
    @websocket_api.async_response
    async def ws_load_recipe(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        try:
            recipe = await manager.async_load_recipe(msg["url"])
            connection.send_result(
                msg["id"], {"recipe": recipe, "state": manager.get_full_state()}
            )
        except Exception as err:  # noqa: BLE001
            connection.send_error(msg["id"], "load_failed", str(err))

    @websocket_api.websocket_command(
        {vol.Required("type"): f"{DOMAIN}/set_step", vol.Required("step"): int}
    )
    @websocket_api.async_response
    async def ws_set_step(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        await manager.async_set_step(msg["step"])
        connection.send_result(msg["id"], manager.get_full_state())

    @websocket_api.websocket_command(
        {
            vol.Required("type"): f"{DOMAIN}/toggle_ingredient",
            vol.Required("index"): int,
        }
    )
    @websocket_api.async_response
    async def ws_toggle_ingredient(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        await manager.async_toggle_ingredient(msg["index"])
        connection.send_result(msg["id"], manager.get_full_state())

    @websocket_api.websocket_command(
        {vol.Required("type"): f"{DOMAIN}/toggle_pin", vol.Required("recipe_id"): str}
    )
    @websocket_api.async_response
    async def ws_toggle_pin(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        try:
            await manager.async_toggle_pin(msg["recipe_id"])
            connection.send_result(msg["id"], manager.get_full_state())
        except Exception as err:  # noqa: BLE001
            connection.send_error(msg["id"], "pin_failed", str(err))

    @websocket_api.websocket_command(
        {
            vol.Required("type"): f"{DOMAIN}/set_meal",
            vol.Required("recipe_id"): str,
            vol.Required("meal_slot"): vol.Any(str, None),
        }
    )
    @websocket_api.async_response
    async def ws_set_meal(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        try:
            await manager.async_set_meal_slot(msg["recipe_id"], msg["meal_slot"])
            connection.send_result(msg["id"], manager.get_full_state())
        except Exception as err:  # noqa: BLE001
            connection.send_error(msg["id"], "meal_failed", str(err))

    @websocket_api.websocket_command(
        {
            vol.Required("type"): f"{DOMAIN}/delete_recipe",
            vol.Required("recipe_id"): str,
        }
    )
    @websocket_api.async_response
    async def ws_delete_recipe(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        await manager.async_delete_recipe(msg["recipe_id"])
        connection.send_result(msg["id"], manager.get_full_state())

    @websocket_api.websocket_command(
        {
            vol.Required("type"): f"{DOMAIN}/start_timer",
            vol.Required("seconds"): int,
            vol.Required("label"): str,
            vol.Optional("step_index"): vol.Any(int, None),
        }
    )
    @websocket_api.async_response
    async def ws_start_timer(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        await manager.async_start_timer(
            msg["seconds"], msg["label"], msg.get("step_index")
        )
        connection.send_result(msg["id"], manager.get_full_state())

    @websocket_api.websocket_command(
        {
            vol.Required("type"): f"{DOMAIN}/cancel_timer",
            vol.Required("timer_id"): str,
        }
    )
    @websocket_api.async_response
    async def ws_cancel_timer(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        await manager.async_cancel_timer(msg["timer_id"])
        connection.send_result(msg["id"], manager.get_full_state())

    @websocket_api.websocket_command(
        {
            vol.Required("type"): f"{DOMAIN}/add_to_todo",
            vol.Optional("todo_entity"): vol.Any(str, None),
            vol.Optional("items"): vol.Any([str], None),
        }
    )
    @websocket_api.async_response
    async def ws_add_to_todo(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        try:
            added = await manager.async_add_ingredients_to_todo(
                msg.get("todo_entity"), msg.get("items")
            )
            connection.send_result(msg["id"], {"added": added})
        except Exception as err:  # noqa: BLE001
            connection.send_error(msg["id"], "todo_failed", str(err))

    @websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/speak_step"})
    @websocket_api.async_response
    async def ws_speak_step(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        try:
            await manager.async_speak_current_step()
            connection.send_result(msg["id"], {"ok": True})
        except Exception as err:  # noqa: BLE001
            connection.send_error(msg["id"], "speak_failed", str(err))

    @websocket_api.websocket_command(
        {
            vol.Required("type"): f"{DOMAIN}/update_inventory",
            vol.Required("inventory"): vol.In(["bar", "pantry"]),
            vol.Required("action"): vol.In(["add", "remove"]),
            vol.Required("items"): [str],
        }
    )
    @websocket_api.async_response
    async def ws_update_inventory(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        await manager.async_update_inventory(
            msg["inventory"], msg["action"], msg["items"]
        )
        connection.send_result(msg["id"], manager.get_full_state())

    @websocket_api.websocket_command(
        {
            vol.Required("type"): f"{DOMAIN}/search_from_inventory",
            vol.Required("mode"): vol.In(["food", "cocktail"]),
        }
    )
    @websocket_api.async_response
    async def ws_search_from_inventory(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
    ) -> None:
        manager = _get_manager(hass)
        mode = msg["mode"]
        items = manager.my_bar if mode == "cocktail" else manager.my_pantry
        try:
            results = await manager.async_search_by_ingredients(items, mode=mode)
            connection.send_result(msg["id"], {"results": results})
        except Exception as err:  # noqa: BLE001
            connection.send_error(msg["id"], "search_failed", str(err))

    for cmd in (
        ws_get_state,
        ws_search,
        ws_search_cocktails,
        ws_search_by_ingredients,
        ws_load_recipe,
        ws_set_step,
        ws_toggle_ingredient,
        ws_toggle_pin,
        ws_set_meal,
        ws_delete_recipe,
        ws_start_timer,
        ws_cancel_timer,
        ws_add_to_todo,
        ws_speak_step,
        ws_update_inventory,
        ws_search_from_inventory,
    ):
        websocket_api.async_register_command(hass, cmd)


def _async_register_services(hass: HomeAssistant) -> None:
    """Register Home Assistant services once."""
    if hass.data.get(f"{DOMAIN}_services_registered"):
        return
    hass.data[f"{DOMAIN}_services_registered"] = True

    async def svc_search(call: ServiceCall) -> ServiceResponse:
        manager = _get_manager(hass)
        results = await manager.async_search(call.data["query"])
        return {"results": results}

    async def svc_search_cocktails(call: ServiceCall) -> ServiceResponse:
        manager = _get_manager(hass)
        results = await manager.async_search_cocktails(call.data["query"])
        return {"results": results}

    async def svc_search_by_ingredients(call: ServiceCall) -> ServiceResponse:
        manager = _get_manager(hass)
        raw = call.data["ingredients"]
        items = (
            [s.strip() for s in raw.split(",") if s.strip()]
            if isinstance(raw, str)
            else list(raw)
        )
        results = await manager.async_search_by_ingredients(
            items, mode=call.data.get("mode", "food")
        )
        return {"results": results}

    async def svc_start_recipe(call: ServiceCall) -> ServiceResponse:
        manager = _get_manager(hass)
        url = call.data.get("url")
        query = call.data.get("query")
        if url:
            recipe = await manager.async_load_recipe(url)
        elif query:
            recipe = await manager.async_start_recipe_by_query(query)
        else:
            raise HomeAssistantError("Vnesi 'query' ali 'url' recepta.")
        return {
            "recipe": recipe["title"],
            "servings": recipe.get("servings"),
            "ingredients": recipe.get("ingredients", []),
            "step": _format_step_response(manager),
        }

    async def svc_next_step(call: ServiceCall) -> ServiceResponse:
        manager = _get_manager(hass)
        await manager.async_next_step()
        return _format_step_response(manager)

    async def svc_prev_step(call: ServiceCall) -> ServiceResponse:
        manager = _get_manager(hass)
        await manager.async_prev_step()
        return _format_step_response(manager)

    async def svc_current_step(call: ServiceCall) -> ServiceResponse:
        manager = _get_manager(hass)
        return _format_step_response(manager)

    async def svc_start_timer(call: ServiceCall) -> ServiceResponse:
        manager = _get_manager(hass)
        seconds = call.data.get("seconds")
        minutes = call.data.get("minutes")
        label = call.data.get("label")

        if seconds is None and minutes is not None:
            seconds = int(float(minutes) * 60)

        if seconds is None:
            recipe = manager.active_recipe
            timers = (
                recipe["steps"][manager.current_step].get("timers", [])
                if recipe and recipe.get("steps")
                else []
            )
            if not timers:
                raise HomeAssistantError(
                    "V trenutnem koraku ni zaznanega časovnika in trajanje ni bilo podano."
                )
            seconds = timers[0]["seconds"]
            label = label or timers[0]["label"]

        timer_obj = await manager.async_start_timer(
            int(seconds),
            label or "Kuharski časovnik",
            manager.current_step if manager.active_recipe else None,
        )
        return {"timer": timer_obj}

    async def svc_add_to_todo(call: ServiceCall) -> ServiceResponse:
        manager = _get_manager(hass)
        added = await manager.async_add_ingredients_to_todo(call.data.get("todo_entity"))
        return {"added": added}

    async def svc_import_url(call: ServiceCall) -> ServiceResponse:
        manager = _get_manager(hass)
        recipe = await manager.async_load_recipe(
            call.data["url"],
            save_to_cookbook=bool(call.data.get("save_to_cookbook", True)),
        )
        return {"recipe": recipe["title"], "url": recipe["url"]}

    hass.services.async_register(
        DOMAIN,
        "search_recipes",
        svc_search,
        schema=vol.Schema({vol.Required("query"): cv.string}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "search_cocktails",
        svc_search_cocktails,
        schema=vol.Schema({vol.Required("query"): cv.string}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "search_by_ingredients",
        svc_search_by_ingredients,
        schema=vol.Schema(
            {
                vol.Required("ingredients"): vol.Any(cv.string, [cv.string]),
                vol.Optional("mode", default="food"): vol.In(["food", "cocktail"]),
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "start_recipe",
        svc_start_recipe,
        schema=vol.Schema(
            {
                vol.Optional("query"): cv.string,
                vol.Optional("url"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "next_step",
        svc_next_step,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "previous_step",
        svc_prev_step,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "current_step",
        svc_current_step,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "start_timer",
        svc_start_timer,
        schema=vol.Schema(
            {
                vol.Optional("minutes"): vol.Coerce(float),
                vol.Optional("seconds"): vol.Coerce(int),
                vol.Optional("label"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "add_ingredients_to_todo",
        svc_add_to_todo,
        schema=vol.Schema({vol.Optional("todo_entity"): cv.entity_id}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "import_url",
        svc_import_url,
        schema=vol.Schema(
            {
                vol.Required("url"): cv.string,
                vol.Optional("save_to_cookbook", default=True): cv.boolean,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
