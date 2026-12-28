"""Night sensor."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import RhythmConfigEntry
from .entity import RhythmEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RhythmConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the night sensor."""
    async_add_entities([RhythmNightSensor(entry.runtime_data, "night")])


class RhythmNightSensor(RhythmEntity, BinarySensorEntity):
    """On between bedtime and wake-up."""

    @property
    def is_on(self) -> bool | None:
        """Return whether it is night."""
        return self.coordinator.data.night
