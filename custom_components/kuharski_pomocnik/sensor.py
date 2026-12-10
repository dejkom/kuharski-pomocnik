"""Sensor platform for Kuharski pomočnik."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_UPDATE
from .coordinator import KuharskiManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Kuharski pomočnik sensor."""
    manager: KuharskiManager = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([KuharskiSensor(manager, entry)])


class KuharskiSensor(SensorEntity):
    """Represents the current active recipe and cooking progress."""

    _attr_has_entity_name = False
    _attr_name = "Kuharski pomočnik"
    _attr_icon = "mdi:chef-hat"

    def __init__(self, manager: KuharskiManager, entry: ConfigEntry) -> None:
        self._manager = manager
        self._attr_unique_id = f"{entry.entry_id}_status"

    @property
    def native_value(self) -> str:
        """Return active recipe title or ready state."""
        recipe = self._manager.active_recipe
        return recipe["title"] if recipe else "Pripravljen"

    @property
    def extra_state_attributes(self) -> dict:
        """Return lightweight cooking state attributes."""
        return self._manager.get_sensor_attributes()

    async def async_added_to_hass(self) -> None:
        """Subscribe to manager updates."""
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATE, self._handle_update)
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()
