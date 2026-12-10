"""Constants for the Kuharski pomočnik integration."""

DOMAIN = "kuharski_pomocnik"
STORAGE_KEY = f"{DOMAIN}_storage"
STORAGE_VERSION = 1

CONF_NOTIFY_SATELLITE = "notify_satellite"
CONF_TODO_ENTITY = "todo_entity"

CARD_URL = f"/{DOMAIN}/kuharski-pomocnik-card.js"
EVENT_TIMER_FINISHED = f"{DOMAIN}_timer_finished"
SIGNAL_UPDATE = f"{DOMAIN}_update"

MEAL_SLOTS = ("breakfast", "lunch", "dinner")
