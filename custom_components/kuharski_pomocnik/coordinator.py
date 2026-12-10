"""State and timer manager for Kuharski pomočnik."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any
import uuid

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_NOTIFY_SATELLITE,
    CONF_TODO_ENTITY,
    EVENT_SEARCH,
    EVENT_TIMER_FINISHED,
    MEAL_SLOTS,
    SIGNAL_UPDATE,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .okusno import (
    async_fetch_recipe,
    async_search_by_ingredients,
    async_search_cocktails,
    async_search_recipes,
)

_LOGGER = logging.getLogger(__name__)


class KuharskiManager:
    """Manages saved recipes, active cooking step, and cooking timers."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.saved_recipes: dict[str, dict[str, Any]] = {}
        self.active_recipe_id: str | None = None
        self.current_step: int = 0
        self.checked_ingredients: list[int] = []
        self.active_timers: dict[str, dict[str, Any]] = {}
        self._timer_unsubs: dict[str, Any] = {}
        self.last_search_query: str = ""
        self.last_search_results: list[dict[str, Any]] = []
        self.last_action: str | None = None
        self.updated_at: str = dt_util.utcnow().isoformat()

    @property
    def notify_satellite(self) -> str | None:
        """Return configured assist_satellite entity ID if set."""
        return self.entry.options.get(
            CONF_NOTIFY_SATELLITE, self.entry.data.get(CONF_NOTIFY_SATELLITE)
        )

    @property
    def todo_entity(self) -> str | None:
        """Return configured todo entity ID if set."""
        return self.entry.options.get(
            CONF_TODO_ENTITY, self.entry.data.get(CONF_TODO_ENTITY)
        )

    @property
    def active_recipe(self) -> dict[str, Any] | None:
        """Return the currently active recipe dict."""
        if not self.active_recipe_id:
            return None
        return self.saved_recipes.get(self.active_recipe_id)

    async def async_load(self) -> None:
        """Load persisted recipes and state from HA storage."""
        data = await self._store.async_load()
        if isinstance(data, dict):
            self.saved_recipes = data.get("saved_recipes") or {}
            self.active_recipe_id = data.get("active_recipe_id")
            self.current_step = int(data.get("current_step") or 0)
            self.checked_ingredients = list(data.get("checked_ingredients") or [])
        self._notify_update()

    async def async_save(self) -> None:
        """Persist recipes and active state to HA storage."""
        await self._store.async_save(
            {
                "saved_recipes": self.saved_recipes,
                "active_recipe_id": self.active_recipe_id,
                "current_step": self.current_step,
                "checked_ingredients": self.checked_ingredients,
            }
        )
        self._notify_update()

    def _notify_update(self) -> None:
        """Update timestamp and notify listeners."""
        self.updated_at = dt_util.utcnow().isoformat()
        async_dispatcher_send(self.hass, SIGNAL_UPDATE)

    async def async_unload(self) -> None:
        """Cancel all active timer listeners on unload."""
        for unsub in self._timer_unsubs.values():
            unsub()
        self._timer_unsubs.clear()
        self.active_timers.clear()

    async def async_search(self, query: str) -> list[dict[str, Any]]:
        """Search recipes on okusno.je."""
        session = async_get_clientsession(self.hass)
        results = await async_search_recipes(session, query)
        self.last_search_query = query.strip()
        self.last_search_results = results
        self.last_action = "search"
        self.hass.bus.async_fire(
            EVENT_SEARCH, {"query": self.last_search_query, "count": len(results)}
        )
        self._notify_update()
        return results

    async def async_search_cocktails(self, query: str) -> list[dict[str, Any]]:
        """Search cocktails on okusno.je / TheCocktailDB."""
        session = async_get_clientsession(self.hass)
        results = await async_search_cocktails(session, query)
        self.last_search_query = query.strip()
        self.last_search_results = results
        self.last_action = "search"
        self.hass.bus.async_fire(
            EVENT_SEARCH, {"query": self.last_search_query, "count": len(results)}
        )
        self._notify_update()
        return results

    async def async_search_by_ingredients(
        self, ingredients: list[str], mode: str = "food"
    ) -> list[dict[str, Any]]:
        """Search recipes or cocktails by available ingredients."""
        session = async_get_clientsession(self.hass)
        results = await async_search_by_ingredients(session, ingredients, mode=mode)
        self.last_search_query = ", ".join(i.strip() for i in ingredients if i.strip())
        self.last_search_results = results
        self.last_action = "search"
        self.hass.bus.async_fire(
            EVENT_SEARCH, {"query": self.last_search_query, "count": len(results)}
        )
        self._notify_update()
        return results

    async def async_load_recipe(self, url_or_id: str) -> dict[str, Any]:
        """Fetch a recipe (or reuse saved), set it active, and reset step."""
        if url_or_id.startswith("cocktaildb://"):
            recipe_id = f"cocktaildb_{url_or_id.split('://', 1)[1].strip('/')}"
        else:
            recipe_id = url_or_id.rstrip("/").rsplit("/", 1)[-1]
        existing = self.saved_recipes.get(recipe_id)

        if existing and existing.get("steps"):
            recipe = existing
        else:
            session = async_get_clientsession(self.hass)
            recipe = await async_fetch_recipe(session, url_or_id)
            recipe["pinned"] = bool(existing.get("pinned")) if existing else False
            recipe["meal_slot"] = existing.get("meal_slot") if existing else None
            recipe["saved_at"] = dt_util.utcnow().isoformat()
            self.saved_recipes[recipe["id"]] = recipe
        self.active_recipe_id = recipe["id"]
        self.current_step = 0
        self.checked_ingredients = []
        self.last_action = "load_recipe"
        await self.async_save()
        return recipe

    async def async_start_recipe_by_query(self, query: str) -> dict[str, Any]:
        """Search okusno.je for query and load the top result."""
        results = await self.async_search(query)
        if not results:
            raise ValueError(f"Za '{query}' ni bilo najdenih receptov na okusno.je.")
        return await self.async_load_recipe(results[0]["url"])

    async def async_set_step(self, step_index: int) -> dict[str, Any] | None:
        """Jump to a specific step in the active recipe."""
        recipe = self.active_recipe
        if not recipe or not recipe.get("steps"):
            return None
        max_idx = len(recipe["steps"]) - 1
        self.current_step = max(0, min(int(step_index), max_idx))
        self.last_action = "step"
        await self.async_save()
        return recipe["steps"][self.current_step]

    async def async_next_step(self) -> dict[str, Any] | None:
        """Advance to the next step."""
        return await self.async_set_step(self.current_step + 1)

    async def async_prev_step(self) -> dict[str, Any] | None:
        """Go back to the previous step."""
        return await self.async_set_step(self.current_step - 1)

    async def async_toggle_ingredient(self, index: int) -> list[int]:
        """Toggle checked state of an ingredient."""
        idx = int(index)
        if idx in self.checked_ingredients:
            self.checked_ingredients.remove(idx)
        else:
            self.checked_ingredients.append(idx)
        await self.async_save()
        return self.checked_ingredients

    async def async_toggle_pin(self, recipe_id: str) -> bool:
        """Toggle pinned status of a saved recipe."""
        recipe = self.saved_recipes.get(recipe_id)
        if not recipe:
            raise ValueError(f"Recept '{recipe_id}' ni najden.")
        recipe["pinned"] = not bool(recipe.get("pinned"))
        await self.async_save()
        return bool(recipe["pinned"])

    async def async_set_meal_slot(
        self, recipe_id: str, meal_slot: str | None
    ) -> str | None:
        """Assign or clear a meal slot (breakfast, lunch, dinner) for today."""
        recipe = self.saved_recipes.get(recipe_id)
        if not recipe:
            raise ValueError(f"Recept '{recipe_id}' ni najden.")
        if meal_slot and meal_slot not in MEAL_SLOTS:
            raise ValueError(f"Neveljaven obrok: {meal_slot}")

        if meal_slot:
            for rid, item in self.saved_recipes.items():
                if rid != recipe_id and item.get("meal_slot") == meal_slot:
                    item["meal_slot"] = None

        recipe["meal_slot"] = meal_slot
        await self.async_save()
        return meal_slot

    async def async_delete_recipe(self, recipe_id: str) -> None:
        """Delete a saved recipe."""
        if recipe_id in self.saved_recipes:
            del self.saved_recipes[recipe_id]
        if self.active_recipe_id == recipe_id:
            self.active_recipe_id = next(iter(self.saved_recipes), None)
            self.current_step = 0
            self.checked_ingredients = []
        await self.async_save()

    async def async_start_timer(
        self, seconds: int, label: str, step_index: int | None = None
    ) -> dict[str, Any]:
        """Start a cooking timer (via voice_satellite if configured, else internal)."""
        duration = max(1, int(seconds))
        clean_label = label.strip() or "Kuharski časovnik"

        satellite = self.notify_satellite
        if satellite and self.hass.services.has_service("voice_satellite", "start_timer"):
            hours = duration // 3600
            minutes = (duration % 3600) // 60
            secs = duration % 60
            await self.hass.services.async_call(
                "voice_satellite",
                "start_timer",
                {
                    "entity_id": satellite,
                    "name": clean_label,
                    "hours": hours,
                    "minutes": minutes,
                    "seconds": secs,
                },
                blocking=True,
            )
            return {
                "id": "voice_satellite",
                "label": clean_label,
                "duration_sec": duration,
                "backend": "voice_satellite",
                "satellite": satellite,
            }

        timer_id = uuid.uuid4().hex[:8]
        ends_at = dt_util.utcnow() + timedelta(seconds=duration)

        timer_obj = {
            "id": timer_id,
            "label": clean_label,
            "duration_sec": duration,
            "ends_at": ends_at.isoformat(),
            "step_index": step_index,
        }
        self.active_timers[timer_id] = timer_obj

        @callback
        def _on_timer_done(_now: Any) -> None:
            self.hass.async_create_task(self._async_handle_timer_expired(timer_id))

        self._timer_unsubs[timer_id] = async_track_point_in_time(
            self.hass, _on_timer_done, ends_at
        )
        self._notify_update()
        return timer_obj

    async def _async_handle_timer_expired(self, timer_id: str) -> None:
        """Handle timer expiration: fire event and announce on satellite."""
        timer_obj = self.active_timers.pop(timer_id, None)
        self._timer_unsubs.pop(timer_id, None)
        if not timer_obj:
            return

        self._notify_update()

        recipe_title = self.active_recipe.get("title") if self.active_recipe else None
        self.hass.bus.async_fire(
            EVENT_TIMER_FINISHED,
            {
                "timer_id": timer_id,
                "label": timer_obj["label"],
                "duration_sec": timer_obj["duration_sec"],
                "recipe_title": recipe_title,
            },
        )

        satellite = self.notify_satellite
        if satellite:
            try:
                await self.hass.services.async_call(
                    "assist_satellite",
                    "announce",
                    {
                        "entity_id": satellite,
                        "message": f"Časovnik je potekel: {timer_obj['label']}.",
                    },
                    blocking=False,
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning(
                    "Obvestilo na satelit %s ni uspelo: %s", satellite, err
                )

    async def async_cancel_timer(self, timer_id: str) -> bool:
        """Cancel an active timer."""
        unsub = self._timer_unsubs.pop(timer_id, None)
        if unsub:
            unsub()
        removed = self.active_timers.pop(timer_id, None) is not None
        if removed:
            self._notify_update()
        return removed

    async def async_speak_current_step(self) -> None:
        """Speak the current recipe step directly on the satellite's media player (no overlay)."""
        satellite = self.notify_satellite
        if not satellite:
            raise ValueError("Glasovni satelit za obvestila ni nastavljen.")
        recipe = self.active_recipe
        if not recipe or not recipe.get("steps"):
            raise ValueError("Trenutno ni izbranega recepta.")
        step_text = recipe["steps"][self.current_step]["text"]

        slug = satellite.split(".", 1)[1] if "." in satellite else satellite
        media_player_id = f"media_player.{slug}"

        if self.hass.states.get(media_player_id) and self.hass.services.has_service("tts", "speak"):
            if self.hass.states.get("tts.piper"):
                await self.hass.services.async_call(
                    "tts",
                    "speak",
                    {
                        "entity_id": "tts.piper",
                        "media_player_entity_id": media_player_id,
                        "message": step_text,
                        "language": "sl_SI",
                        "options": {"voice": "sl_SI-artur-medium"},
                        "cache": True,
                    },
                    blocking=False,
                )
                return
            tts_entities = self.hass.states.async_entity_ids("tts")
            if tts_entities:
                await self.hass.services.async_call(
                    "tts",
                    "speak",
                    {
                        "entity_id": tts_entities[0],
                        "media_player_entity_id": media_player_id,
                        "message": step_text,
                        "cache": True,
                    },
                    blocking=False,
                )
                return

        await self.hass.services.async_call(
            "assist_satellite",
            "announce",
            {"entity_id": satellite, "message": step_text},
            blocking=False,
        )

    async def async_add_ingredients_to_todo(
        self,
        todo_entity_id: str | None = None,
        items: list[str] | None = None,
    ) -> int:
        """Add unchecked ingredients (or explicit items) to a HA todo list."""
        target = todo_entity_id or self.todo_entity
        if not target:
            todo_states = self.hass.states.async_entity_ids("todo")
            if not todo_states:
                raise ValueError("V Home Assistantu ni najdenega nakupovalnega seznama (todo).")
            target = todo_states[0]

        if items is not None:
            to_add = [str(i).strip() for i in items if str(i).strip()]
        else:
            recipe = self.active_recipe
            if not recipe:
                raise ValueError("Trenutno ni izbranega recepta.")
            to_add = [
                ing
                for idx, ing in enumerate(recipe.get("ingredients") or [])
                if idx not in self.checked_ingredients
            ]

        added = 0
        for ing in to_add:
            await self.hass.services.async_call(
                "todo",
                "add_item",
                {"entity_id": target, "item": ing},
                blocking=True,
            )
            added += 1
        return added

    def get_full_state(self) -> dict[str, Any]:
        """Return full state payload for the Lovelace card."""
        return {
            "saved_recipes": list(self.saved_recipes.values()),
            "active_recipe_id": self.active_recipe_id,
            "current_step": self.current_step,
            "checked_ingredients": self.checked_ingredients,
            "active_timers": list(self.active_timers.values()),
            "last_search_query": self.last_search_query,
            "last_search_results": self.last_search_results,
            "last_action": self.last_action,
            "notify_satellite": self.notify_satellite,
            "updated_at": self.updated_at,
        }

    def get_sensor_attributes(self) -> dict[str, Any]:
        """Return lightweight attributes for sensor.kuharski_pomocnik."""
        recipe = self.active_recipe
        steps = recipe.get("steps") if recipe else []
        step_obj = (
            steps[self.current_step]
            if recipe and steps and 0 <= self.current_step < len(steps)
            else None
        )
        return {
            "active_recipe_id": self.active_recipe_id,
            "active_recipe_title": recipe.get("title") if recipe else None,
            "current_step": self.current_step + 1 if step_obj else 0,
            "total_steps": len(steps) if steps else 0,
            "current_step_text": step_obj.get("text") if step_obj else None,
            "current_step_timers": step_obj.get("timers", []) if step_obj else [],
            "active_timers": list(self.active_timers.values()),
            "saved_count": len(self.saved_recipes),
            "pinned_count": sum(
                1 for r in self.saved_recipes.values() if r.get("pinned")
            ),
            "updated_at": self.updated_at,
        }
