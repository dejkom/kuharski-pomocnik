"""Constants for the Kuharski pomočnik integration."""

DOMAIN = "kuharski_pomocnik"
STORAGE_KEY = f"{DOMAIN}_storage"
STORAGE_VERSION = 1

CONF_NOTIFY_SATELLITE = "notify_satellite"
CONF_TODO_ENTITY = "todo_entity"
CONF_PIPELINES = "pipelines"
CONF_AI_TASK = "ai_task_entity"
CONF_AUTO_TRANSLATE = "auto_translate"
CONF_RECIPE_SOURCES = "recipe_sources"

DEFAULT_RECIPE_SOURCES = ["okusno"]
AVAILABLE_RECIPE_SOURCES = ("okusno", "domacica", "pequerecetas", "seriouseats", "allrecipes")

CARD_VERSION = "1.5.1"
CARD_URL = f"/{DOMAIN}/kuharski-pomocnik-card.js"
CARD_JS_URL = f"{CARD_URL}?v={CARD_VERSION}"
EVENT_TIMER_FINISHED = f"{DOMAIN}_timer_finished"
EVENT_SEARCH = f"{DOMAIN}_search"
SIGNAL_UPDATE = f"{DOMAIN}_update"

MEAL_SLOTS = ("breakfast", "lunch", "dinner", "cocktail")
