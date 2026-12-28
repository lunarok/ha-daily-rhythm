"""Diagnostics."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .coordinator import RhythmConfigEntry, describe
from .model import entry_chain


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: RhythmConfigEntry
) -> dict[str, Any]:
    """Return the rules and the times of the coming week."""
    coordinator = entry.runtime_data
    schedule = await coordinator.async_schedule(dt_util.now().date(), 7)
    return {
        "rhythms": [
            {
                "name": item.title,
                "data": dict(item.data),
                "rules": [
                    {"name": rule.title, **rule.data}
                    for rule in item.subentries.values()
                ],
            }
            for item in entry_chain(hass, entry)
        ],
        "night": coordinator.data.night,
        "schedule": [
            {
                "date": day.isoformat(),
                **{
                    kind.value: describe(item, detailed=True)
                    for kind, item in times.items()
                },
            }
            for day, times in schedule
        ],
    }
