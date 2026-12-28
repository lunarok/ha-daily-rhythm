"""Wake-up, bedtime and rule sensors."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import RhythmConfigEntry, RhythmCoordinator, describe, describe_source
from .engine import Kind
from .entity import RhythmEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RhythmConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            *(RhythmTimeSensor(coordinator, kind) for kind in Kind),
            RhythmRuleSensor(coordinator),
        ]
    )


class RhythmTimeSensor(RhythmEntity, SensorEntity):
    """The next wake-up or the next bedtime."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: RhythmCoordinator, kind: Kind) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, kind.value)
        self._kind = kind

    @property
    def native_value(self) -> datetime | None:
        """Return the moment."""
        return self.coordinator.data.upcoming[self._kind].moment

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return where the time comes from."""
        return describe(self.coordinator.data.upcoming[self._kind])


class RhythmRuleSensor(RhythmEntity, SensorEntity):
    """The rule that gives the next change."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: RhythmCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, "rule")

    @property
    def native_value(self) -> str | None:
        """Return the name of the rule, or what replaces it."""
        if (change := self.coordinator.data.next_change) is None:
            return None
        return change.rule or change.reason

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the source of the time, and the limit applied."""
        if (change := self.coordinator.data.next_change) is None:
            return None
        return describe_source(change)
