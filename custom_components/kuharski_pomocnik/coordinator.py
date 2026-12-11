"""State, inventory, pipeline, and timer manager for Kuharski pomočnik."""

from __future__ import annotations

from datetime import timedelta
import json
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
    CONF_AI_TASK,
    CONF_AUTO_TRANSLATE,
    CONF_NOTIFY_SATELLITE,
    CONF_PIPELINES,
    CONF_RECIPE_SOURCES,
    CONF_TODO_ENTITY,
    DEFAULT_RECIPE_SOURCES,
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
    async_search_multi,
    extract_timers_from_step,
)

_LOGGER = logging.getLogger(__name__)


class KuharskiManager:
    """Manages saved recipes, active recipe, inventory, pipelines, and timers."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.saved_recipes: dict[str, dict[str, Any]] = {}
        self.active_recipe: dict[str, Any] | None = None
        self.active_recipe_id: str | None = None
        self.current_step: int = 0
        self.checked_ingredients: list[int] = []
        self.my_bar: list[str] = []
        self.my_pantry: list[str] = []
        self.active_timers: dict[str, dict[str, Any]] = {}
        self._timer_unsubs: dict[str, Any] = {}
        self.last_search_query: str = ""
        self.last_search_results: list[dict[str, Any]] = []
        self.last_action: str | None = None
        self.updated_at: str = dt_util.utcnow().isoformat()

    def _opt(self, key: str, default: Any = None) -> Any:
        return self.entry.options.get(key, self.entry.data.get(key, default))

    @property
    def notify_satellite(self) -> str | None:
        """Return configured assist_satellite entity ID if set."""
        return self._opt(CONF_NOTIFY_SATELLITE)

    @property
    def todo_entity(self) -> str | None:
        """Return configured todo entity ID if set."""
        return self._opt(CONF_TODO_ENTITY)

    @property
    def ai_task_entity(self) -> str | None:
        """Return configured ai_task entity ID if set."""
        return self._opt(CONF_AI_TASK)

    @property
    def auto_translate(self) -> bool:
        """Return True if foreign recipes should always be translated to primary language."""
        return bool(self._opt(CONF_AUTO_TRANSLATE, False))

    @property
    def recipe_sources(self) -> list[str]:
        """Return enabled recipe search sources."""
        sources = self._opt(CONF_RECIPE_SOURCES)
        return list(sources) if sources else list(DEFAULT_RECIPE_SOURCES)

    def get_configured_pipelines(self) -> list[Any]:
        """Return Assist pipelines ordered by user selection (or all pipelines)."""
        try:
            from homeassistant.components import assist_pipeline

            all_pipelines = list(assist_pipeline.async_get_pipelines(self.hass))
        except Exception:  # noqa: BLE001
            return []

        selected_ids: list[str] = list(self._opt(CONF_PIPELINES) or [])
        if not selected_ids:
            return all_pipelines

        by_id = {p.id: p for p in all_pipelines}
        ordered = [by_id[pid] for pid in selected_ids if pid in by_id]
        return ordered or all_pipelines

    def get_primary_language(self) -> str:
        """Return 2-letter language code of the primary configured pipeline."""
        pipelines = self.get_configured_pipelines()
        if pipelines and getattr(pipelines[0], "language", None):
            return str(pipelines[0].language)[:2].lower()
        return "sl"

    def get_tts_for_language(self, lang_code: str) -> dict[str, Any] | None:
        """Find TTS engine/language/voice from configured pipelines matching lang_code."""
        target = (lang_code or "sl")[:2].lower()
        for p in self.get_configured_pipelines():
            p_lang = str(getattr(p, "language", "") or "")[:2].lower()
            tts_engine = getattr(p, "tts_engine", None)
            if p_lang == target and tts_engine:
                return {
                    "entity_id": tts_engine,
                    "language": getattr(p, "tts_language", None),
                    "voice": getattr(p, "tts_voice", None),
                }
        return None

    async def async_load(self) -> None:
        """Load persisted recipes, inventory, and state from HA storage."""
        data = await self._store.async_load()
        if isinstance(data, dict):
            self.saved_recipes = data.get("saved_recipes") or {}
            self.active_recipe_id = data.get("active_recipe_id")
            self.active_recipe = data.get("active_recipe") or (
                self.saved_recipes.get(self.active_recipe_id)
                if self.active_recipe_id
                else None
            )
            self.current_step = int(data.get("current_step") or 0)
            self.checked_ingredients = list(data.get("checked_ingredients") or [])
            self.my_bar = list(data.get("my_bar") or [])
            self.my_pantry = list(data.get("my_pantry") or [])
        self._notify_update()

    async def async_save(self) -> None:
        """Persist recipes, inventory, and active state to HA storage."""
        await self._store.async_save(
            {
                "saved_recipes": self.saved_recipes,
                "active_recipe": self.active_recipe,
                "active_recipe_id": self.active_recipe_id,
                "current_step": self.current_step,
                "checked_ingredients": self.checked_ingredients,
                "my_bar": self.my_bar,
                "my_pantry": self.my_pantry,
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
        """Search recipes across all enabled sources."""
        session = async_get_clientsession(self.hass)
        results = await async_search_multi(session, query, self.recipe_sources)
        self.last_search_query = query.strip()
        self.last_search_results = results
        self.last_action = "search"
        self.hass.bus.async_fire(
            EVENT_SEARCH, {"query": self.last_search_query, "count": len(results)}
        )
        self._notify_update()
        return results

    async def async_search_cocktails(self, query: str) -> list[dict[str, Any]]:
        """Search cocktails on TheCocktailDB."""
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

    async def async_maybe_translate_recipe(self, recipe: dict[str, Any]) -> dict[str, Any]:
        """Translate recipe to primary language via AI Task if needed."""
        primary_lang = self.get_primary_language()
        recipe_lang = (recipe.get("language") or "sl")[:2].lower()

        if recipe_lang == primary_lang:
            return recipe

        has_tts_for_lang = self.get_tts_for_language(recipe_lang) is not None
        if has_tts_for_lang and not self.auto_translate:
            return recipe

        ai_entity = self.ai_task_entity
        if not ai_entity:
            ai_entities = self.hass.states.async_entity_ids("ai_task")
            ai_entity = ai_entities[0] if ai_entities else None
        if not ai_entity or not self.hass.services.has_service("ai_task", "generate_data"):
            return recipe

        payload = {
            "title": recipe.get("title", ""),
            "description": recipe.get("description", ""),
            "ingredients": recipe.get("ingredients", []),
            "steps": [s.get("text", "") for s in recipe.get("steps", [])],
        }
        instructions = (
            f"Translate this recipe JSON into natural language '{primary_lang}'. "
            "Convert imperial liquid/weight units (oz, cup, lb) to metric (ml, g) where appropriate. "
            "Return ONLY valid JSON with exact keys: title (string), description (string), "
            "ingredients (array of strings), steps (array of strings, same length as input).\n\n"
            + json.dumps(payload, ensure_ascii=False)
        )

        try:
            resp = await self.hass.services.async_call(
                "ai_task",
                "generate_data",
                {
                    "entity_id": ai_entity,
                    "task_name": f"Translate recipe to {primary_lang}",
                    "instructions": instructions,
                },
                blocking=True,
                return_response=True,
            )
            raw_data = resp.get("data") if isinstance(resp, dict) else None
            if isinstance(raw_data, str):
                raw_data = raw_data.strip().removeprefix("```json").removesuffix("```").strip()
                raw_data = json.loads(raw_data)
            if not isinstance(raw_data, dict):
                return recipe

            if raw_data.get("title"):
                recipe["title"] = str(raw_data["title"])
            if raw_data.get("description"):
                recipe["description"] = str(raw_data["description"])
            if isinstance(raw_data.get("ingredients"), list):
                recipe["ingredients"] = [str(i) for i in raw_data["ingredients"]]

            orig_steps = recipe.get("steps") or []
            new_step_texts = raw_data.get("steps")
            if isinstance(new_step_texts, list) and len(new_step_texts) == len(orig_steps):
                updated_steps = []
                for idx, txt in enumerate(new_step_texts):
                    clean_txt = str(txt).strip()
                    updated_steps.append(
                        {
                            "index": idx,
                            "text": clean_txt,
                            "images": orig_steps[idx].get("images", []),
                            "timers": extract_timers_from_step(clean_txt),
                        }
                    )
                recipe["steps"] = updated_steps

            recipe["language"] = primary_lang
            recipe["translated"] = True
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Samodejni prevod recepta ni uspel: %s", err)

        return recipe

    async def async_load_recipe(
        self, url_or_id: str, save_to_cookbook: bool = False
    ) -> dict[str, Any]:
        """Fetch a recipe (or reuse saved), set it active without polluting saved_recipes."""
        if url_or_id.startswith("cocktaildb://"):
            recipe_id = f"cocktaildb_{url_or_id.split('://', 1)[1].strip('/')}"
        else:
            recipe_id = url_or_id.rstrip("/").rsplit("/", 1)[-1] or "recipe"

        existing = self.saved_recipes.get(recipe_id)
        if existing and existing.get("steps"):
            recipe = dict(existing)
        else:
            session = async_get_clientsession(self.hass)
            recipe = await async_fetch_recipe(session, url_or_id)
            recipe = await self.async_maybe_translate_recipe(recipe)
            recipe["pinned"] = bool(existing.get("pinned")) if existing else False
            recipe["meal_slot"] = existing.get("meal_slot") if existing else None
            recipe["saved_at"] = dt_util.utcnow().isoformat()
            if save_to_cookbook:
                recipe["pinned"] = True
                self.saved_recipes[recipe["id"]] = recipe

        self.active_recipe = recipe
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
        """Toggle pinned status; only starred or meal-assigned recipes stay in saved_recipes."""
        recipe = self.saved_recipes.get(recipe_id)
        if recipe:
            new_pin = not bool(recipe.get("pinned"))
            recipe["pinned"] = new_pin
            if not new_pin and not recipe.get("meal_slot"):
                del self.saved_recipes[recipe_id]
            if self.active_recipe and self.active_recipe.get("id") == recipe_id:
                self.active_recipe["pinned"] = new_pin
            await self.async_save()
            return new_pin

        if self.active_recipe and self.active_recipe.get("id") == recipe_id:
            copy = dict(self.active_recipe)
            copy["pinned"] = True
            self.saved_recipes[recipe_id] = copy
            self.active_recipe["pinned"] = True
            await self.async_save()
            return True

        raise ValueError(f"Recept '{recipe_id}' ni najden.")

    async def async_set_meal_slot(
        self, recipe_id: str, meal_slot: str | None
    ) -> str | None:
        """Assign or clear a meal slot (breakfast, lunch, dinner, cocktail)."""
        if meal_slot and meal_slot not in MEAL_SLOTS:
            raise ValueError(f"Neveljaven obrok: {meal_slot}")

        if meal_slot:
            for rid, item in list(self.saved_recipes.items()):
                if rid != recipe_id and item.get("meal_slot") == meal_slot:
                    item["meal_slot"] = None
                    if not item.get("pinned"):
                        del self.saved_recipes[rid]

        recipe = self.saved_recipes.get(recipe_id)
        if not recipe and self.active_recipe and self.active_recipe.get("id") == recipe_id:
            recipe = dict(self.active_recipe)
            self.saved_recipes[recipe_id] = recipe

        if not recipe:
            raise ValueError(f"Recept '{recipe_id}' ni najden.")

        recipe["meal_slot"] = meal_slot
        if not meal_slot and not recipe.get("pinned"):
            self.saved_recipes.pop(recipe_id, None)

        if self.active_recipe and self.active_recipe.get("id") == recipe_id:
            self.active_recipe["meal_slot"] = meal_slot

        await self.async_save()
        return meal_slot

    async def async_delete_recipe(self, recipe_id: str) -> None:
        """Delete a saved recipe."""
        self.saved_recipes.pop(recipe_id, None)
        if self.active_recipe_id == recipe_id:
            self.active_recipe = None
            self.active_recipe_id = None
            self.current_step = 0
            self.checked_ingredients = []
        await self.async_save()

    async def async_update_inventory(
        self, inventory: str, action: str, items: list[str]
    ) -> list[str]:
        """Add or remove items from my_bar or my_pantry."""
        target_list = self.my_bar if inventory == "bar" else self.my_pantry
        cleaned_items = [i.strip() for i in items if i and i.strip()]

        if action == "add":
            existing_lower = {x.lower() for x in target_list}
            for item in cleaned_items:
                if item.lower() not in existing_lower:
                    target_list.append(item)
                    existing_lower.add(item.lower())
        elif action == "remove":
            remove_lower = {x.lower() for x in cleaned_items}
            target_list[:] = [
                x for x in target_list if x.lower() not in remove_lower
            ]

        await self.async_save()
        return list(target_list)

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
            tts_cfg = (
                self.get_tts_for_language(recipe.get("language") or "sl")
                or self.get_tts_for_language(self.get_primary_language())
            )
            if tts_cfg and tts_cfg.get("entity_id"):
                svc_data: dict[str, Any] = {
                    "entity_id": tts_cfg["entity_id"],
                    "media_player_entity_id": media_player_id,
                    "message": step_text,
                    "cache": True,
                }
                if tts_cfg.get("language"):
                    svc_data["language"] = tts_cfg["language"]
                if tts_cfg.get("voice"):
                    svc_data["options"] = {"voice": tts_cfg["voice"]}
                await self.hass.services.async_call("tts", "speak", svc_data, blocking=False)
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
            "active_recipe": self.active_recipe,
            "active_recipe_id": self.active_recipe_id,
            "current_step": self.current_step,
            "checked_ingredients": self.checked_ingredients,
            "my_bar": self.my_bar,
            "my_pantry": self.my_pantry,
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
            "my_bar_count": len(self.my_bar),
            "my_pantry_count": len(self.my_pantry),
            "updated_at": self.updated_at,
        }
