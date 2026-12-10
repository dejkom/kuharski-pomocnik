"""Constants for the Kuharski pomočnik integration."""

DOMAIN = "kuharski_pomocnik"
STORAGE_KEY = f"{DOMAIN}_storage"
STORAGE_VERSION = 1

CONF_NOTIFY_SATELLITE = "notify_satellite"
CONF_TODO_ENTITY = "todo_entity"

CARD_VERSION = "1.3.1"
CARD_URL = f"/{DOMAIN}/kuharski-pomocnik-card.js"
CARD_JS_URL = f"{CARD_URL}?v={CARD_VERSION}"
EVENT_TIMER_FINISHED = f"{DOMAIN}_timer_finished"
EVENT_SEARCH = f"{DOMAIN}_search"
SIGNAL_UPDATE = f"{DOMAIN}_update"

MEAL_SLOTS = ("breakfast", "lunch", "dinner", "cocktail")
