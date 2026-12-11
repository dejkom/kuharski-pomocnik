"""Native Home Assistant LLM API for Kuharski pomočnik (Voice Assist tools)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm

from .const import DOMAIN
from .coordinator import KuharskiManager


def _get_manager(hass: HomeAssistant) -> KuharskiManager:
    entries: dict[str, KuharskiManager] = hass.data.get(DOMAIN, {})
    for manager in entries.values():
        if isinstance(manager, KuharskiManager):
            return manager
    raise ValueError("Integracija Kuharski pomočnik ni naložena.")


def _step_payload(manager: KuharskiManager) -> dict[str, Any]:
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


class SearchRecipesTool(llm.Tool):
    """Tool to search recipes on okusno.je."""

    name = "kuharski_search_recipes"
    description = "Poišče recepte na portalu okusno.je po imenu jedi ali sestavini."
    parameters = vol.Schema({vol.Required("query"): str})

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        manager = _get_manager(hass)
        results = await manager.async_search(tool_input.tool_args["query"])
        return {
            "results": [
                {
                    "title": r["title"],
                    "url": r["url"],
                    "category": r.get("category", ""),
                    "image": r.get("image", ""),
                }
                for r in results[:5]
            ]
        }


class SearchCocktailsTool(llm.Tool):
    """Tool to search cocktails and drinks."""

    name = "kuharski_search_cocktails"
    description = (
        "Poišče recepte za koktajle na TheCocktailDB po imenu (npr. Negroni, Whiskey Sour) "
        "ali po sestavini (npr. gin, rum, limeta)."
    )
    parameters = vol.Schema({vol.Required("query"): str})

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        manager = _get_manager(hass)
        results = await manager.async_search_cocktails(tool_input.tool_args["query"])
        return {
            "results": [
                {
                    "title": r["title"],
                    "url": r["url"],
                    "category": r.get("category", ""),
                    "image": r.get("image", ""),
                }
                for r in results[:5]
            ]
        }


class SearchByIngredientsTool(llm.Tool):
    """Tool to search recipes or cocktails from available fridge ingredients."""

    name = "kuharski_search_by_ingredients"
    description = (
        "Poišče recepte ali koktajle glede na sestavine, ki jih ima uporabnik na voljo v hladilniku/baru."
    )
    parameters = vol.Schema(
        {
            vol.Required("ingredients"): [str],
            vol.Optional("mode", default="food"): vol.In(["food", "cocktail"]),
        }
    )

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        manager = _get_manager(hass)
        results = await manager.async_search_by_ingredients(
            tool_input.tool_args["ingredients"],
            mode=tool_input.tool_args.get("mode", "food"),
        )
        return {
            "results": [
                {
                    "title": r["title"],
                    "url": r["url"],
                    "category": r.get("category", ""),
                    "image": r.get("image", ""),
                }
                for r in results[:5]
            ]
        }


class StartRecipeTool(llm.Tool):
    """Tool to load and start cooking a recipe."""

    name = "kuharski_start_recipe"
    description = (
        "Naloži recept z okusno.je (po imenu jedi ali URL-ju), ga prikaže na tablici "
        "in vrne prvi korak priprave."
    )
    parameters = vol.Schema(
        {
            vol.Optional("query"): str,
            vol.Optional("url"): str,
        }
    )

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        manager = _get_manager(hass)
        url = tool_input.tool_args.get("url")
        query = tool_input.tool_args.get("query")
        if url:
            recipe = await manager.async_load_recipe(url)
        elif query:
            recipe = await manager.async_start_recipe_by_query(query)
        else:
            return {"error": "Podaj 'query' ali 'url' recepta."}
        return {
            "recipe": recipe["title"],
            "servings": recipe.get("servings"),
            "ingredients_count": len(recipe.get("ingredients") or []),
            "step": _step_payload(manager),
        }


class NextStepTool(llm.Tool):
    """Tool to advance to the next recipe step."""

    name = "kuharski_next_step"
    description = "Premakne aktivni recept na naslednji korak priprave in ga vrne."
    parameters = vol.Schema({})

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        manager = _get_manager(hass)
        await manager.async_next_step()
        return _step_payload(manager)


class PreviousStepTool(llm.Tool):
    """Tool to go back to the previous recipe step."""

    name = "kuharski_previous_step"
    description = "Premakne aktivni recept na prejšnji korak priprave in ga vrne."
    parameters = vol.Schema({})

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        manager = _get_manager(hass)
        await manager.async_prev_step()
        return _step_payload(manager)


class CurrentStepTool(llm.Tool):
    """Tool to read the current recipe step."""

    name = "kuharski_current_step"
    description = "Vrne trenutni korak aktivnega recepta in morebitne predlagane časovnike."
    parameters = vol.Schema({})

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        manager = _get_manager(hass)
        return _step_payload(manager)


class GetIngredientsTool(llm.Tool):
    """Tool to get ingredients of the active recipe."""

    name = "kuharski_get_ingredients"
    description = "Vrne seznam sestavin za trenutno izbrani recept."
    parameters = vol.Schema({})

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        manager = _get_manager(hass)
        recipe = manager.active_recipe
        if not recipe:
            return {"status": "empty", "message": "Trenutno ni izbranega recepta."}
        return {
            "recipe": recipe["title"],
            "servings": recipe.get("servings"),
            "ingredients": recipe.get("ingredients", []),
        }


class StartCookingTimerTool(llm.Tool):
    """Tool to start a cooking timer."""

    name = "kuharski_start_cooking_timer"
    description = (
        "Zažene kuharski časovnik. Če trajanje ni podano, samodejno uporabi "
        "predlagani časovnik iz trenutnega koraka."
    )
    parameters = vol.Schema(
        {
            vol.Optional("minutes"): vol.Coerce(float),
            vol.Optional("seconds"): vol.Coerce(int),
            vol.Optional("label"): str,
        }
    )

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        manager = _get_manager(hass)
        seconds = tool_input.tool_args.get("seconds")
        minutes = tool_input.tool_args.get("minutes")
        label = tool_input.tool_args.get("label")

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
                return {"error": "V trenutnem koraku ni zaznanega časovnika."}
            seconds = timers[0]["seconds"]
            label = label or timers[0]["label"]

        timer_obj = await manager.async_start_timer(
            int(seconds),
            label or "Kuharski časovnik",
            manager.current_step if manager.active_recipe else None,
        )
        return {"started": timer_obj}


class AddToTodoTool(llm.Tool):
    """Tool to add active recipe ingredients to shopping list."""

    name = "kuharski_add_ingredients_to_todo"
    description = "Doda neodkljukane sestavine aktivnega recepta na nakupovalni seznam."
    parameters = vol.Schema({})

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        manager = _get_manager(hass)
        added = await manager.async_add_ingredients_to_todo()
        return {"added": added}


class ManageInventoryTool(llm.Tool):
    """Tool to manage my_bar (drinks) and my_pantry (food) inventory."""

    name = "kuharski_manage_inventory"
    description = (
        "Dodaja, odstranjuje ali prebere sestavine v zalogi uporabnika "
        "(inventory='bar' za Moj bar / pijače, inventory='pantry' za Moje sestavine / hrana)."
    )
    parameters = vol.Schema(
        {
            vol.Required("action"): vol.In(["add", "remove", "list"]),
            vol.Required("inventory"): vol.In(["bar", "pantry"]),
            vol.Optional("items"): [str],
        }
    )

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        manager = _get_manager(hass)
        inv = tool_input.tool_args["inventory"]
        act = tool_input.tool_args["action"]
        items = tool_input.tool_args.get("items") or []
        if act == "list":
            current = manager.my_bar if inv == "bar" else manager.my_pantry
            return {"inventory": inv, "items": list(current)}
        updated = await manager.async_update_inventory(inv, act, items)
        return {"inventory": inv, "action": act, "items": updated}


class AddItemToTodoTool(llm.Tool):
    """Tool to add specific items (e.g. out-of-stock) to the shopping list."""

    name = "kuharski_add_item_to_todo"
    description = "Doda določene izdelke (npr. mleko, gin) na nakupovalni seznam."
    parameters = vol.Schema({vol.Required("items"): [str]})

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        manager = _get_manager(hass)
        added = await manager.async_add_ingredients_to_todo(
            items=tool_input.tool_args["items"]
        )
        return {"added": added, "items": tool_input.tool_args["items"]}


class KuharskiLLMAPI(llm.API):
    """LLM API exposing Kuharski pomočnik tools to Home Assistant Assist."""

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(
            hass=hass,
            id=DOMAIN,
            name="Kuharski pomočnik (Okusno.je)",
        )

    async def async_get_api_instance(
        self, llm_context: llm.LLMContext
    ) -> llm.APIInstance:
        """Return API instance with tools and live active-recipe instructions."""
        live_context = "Trenutno na tablici ni izbranega recepta."
        try:
            manager = _get_manager(self.hass)
            recipe = manager.active_recipe
            if recipe and recipe.get("steps"):
                live_context = (
                    f"Trenutno aktivni recept na tablici je '{recipe['title']}' "
                    f"(korak {manager.current_step + 1} od {len(recipe['steps'])})."
                )
        except ValueError:
            pass

        return llm.APIInstance(
            api=self,
            api_prompt=(
                f"{live_context}\n"
                "Uporabi orodja Kuharski pomočnik, ko uporabnik išče recepte, koktajle, kuha po korakih, "
                "sprašuje po sestavinah ali želi nastaviti kuharski časovnik.\n"
                "Če uporabnik reče 'rabim idejo za kuhanje', 'kaj naj skuham' ali 'kateri koktajl naj naredim' "
                "in še ni naštel sestavin, ga najprej kratko vprašaj: 'Katere sestavine imaš na voljo?'. "
                "Ko jih našteje, pokliči kuharski_search_by_ingredients (za pijače z mode='cocktail') in predlagaj 3 najboljše zadetke.\n"
                "Za koktajle in pijače uporabi kuharski_search_cocktails. Koktajli iz TheCocktailDB imajo "
                "recepte v angleščini — ko govoriš v slovenščini, jih vedno naravno prevedi v slovenščino.\n"
                "Uporabnik lahko recept ali korak kadarkoli ročno zamenja na tablici. Nikoli se ne "
                "zanašaj na prejšnji recept iz zgodovine pogovora — za 'naslednji korak', "
                "'prejšnji korak', 'trenutni korak' ali 'sestavine' VEDNO pokliči ustrezno orodje "
                "in uporabi recept, ki ga vrne orodje.\n"
                "Če uporabnik reče, da je nečesa zmanjkalo (npr. 'Zmanjkalo je mleka', 'Nimam več gina'), "
                "najprej pokliči kuharski_manage_inventory(action='remove', ...) in ga nato VEDNO vprašaj: "
                "'Ali naj to dodam na nakupovalni seznam?'. Če potrdi, pokliči kuharski_add_item_to_todo.\n"
                "Ko uporabnik sprašuje kaj lahko naredi 'iz moje zaloge' ali 'iz mojega bara', najprej "
                "preberi zalogo s kuharski_manage_inventory(action='list', ...) in nato pokliči "
                "kuharski_search_by_ingredients.\n"
                "Ko vrneš korak, ki vsebuje 'suggested_timers', uporabniku preberi korak in ga "
                "vedno prijazno vprašaj, ali želi zagnati predlagani časovnik (npr. 'Ta korak traja "
                "2 minuti, naj zaženem časovnik?'). Če potrdi, pokliči kuharski_start_cooking_timer."
            ),
            llm_context=llm_context,
            tools=[
                SearchRecipesTool(),
                SearchCocktailsTool(),
                SearchByIngredientsTool(),
                StartRecipeTool(),
                NextStepTool(),
                PreviousStepTool(),
                CurrentStepTool(),
                GetIngredientsTool(),
                StartCookingTimerTool(),
                AddToTodoTool(),
                ManageInventoryTool(),
                AddItemToTodoTool(),
            ],
        )
