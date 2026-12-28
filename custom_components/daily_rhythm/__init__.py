"""Daily Rhythm: wake-up and bedtime by household, room or person."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import RhythmConfigEntry, RhythmCoordinator
from .hub import HUB, Hub
from .services import async_setup_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up what all rhythms share."""
    hub = Hub(hass)
    await hub.async_load()
    hass.data[HUB] = hub
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: RhythmConfigEntry) -> bool:
    """Set up a rhythm."""
    hub = hass.data[HUB]
    coordinator = RhythmCoordinator(hass, entry, hub)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    hub.coordinators[entry.entry_id] = coordinator
    coordinator.async_start()
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await hub.async_refresh_family(entry.entry_id, include_self=False)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RhythmConfigEntry) -> bool:
    """Unload a rhythm."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[HUB].coordinators.pop(entry.entry_id, None)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: RhythmConfigEntry) -> None:
    """Clean up after a deleted rhythm."""
    for key in ("missing_entities", "missing_parent"):
        ir.async_delete_issue(hass, DOMAIN, f"{key}_{entry.entry_id}")
    if hub := hass.data.get(HUB):
        await hub.async_remove(entry.entry_id)
        for coordinator in list(hub.coordinators.values()):
            await coordinator.async_parent_removed(entry.entry_id)


async def _async_reload(hass: HomeAssistant, entry: RhythmConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
