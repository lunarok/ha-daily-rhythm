"""Actions."""

from __future__ import annotations

from datetime import date
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_CONFIG_ENTRY_ID, ATTR_DATE
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    MAX_SCHEDULE_DAYS,
    SERVICE_CLEAR_OVERRIDE,
    SERVICE_GET_SCHEDULE,
    SERVICE_SET_OVERRIDE,
)
from .coordinator import RhythmCoordinator, describe
from .engine import Kind
from .hub import HUB

ATTR_START_DATE = "start_date"
ATTR_DAYS = "days"

SCHEMA_GET = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_START_DATE): cv.date,
        vol.Optional(ATTR_DAYS, default=7): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=MAX_SCHEDULE_DAYS)
        ),
    }
)
SCHEMA_SET = vol.All(
    vol.Schema(
        {
            vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
            vol.Required(ATTR_DATE): cv.date,
            vol.Optional(Kind.WAKE.value): cv.time,
            vol.Optional(Kind.BED.value): cv.time,
        }
    ),
    cv.has_at_least_one_key(Kind.WAKE.value, Kind.BED.value),
)
SCHEMA_CLEAR = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_DATE): cv.date,
    }
)


@callback
def _coordinator(call: ServiceCall) -> RhythmCoordinator:
    entry_id = call.data[ATTR_CONFIG_ENTRY_ID]
    entry = call.hass.config_entries.async_get_entry(entry_id)
    if (
        entry is None
        or entry.domain != DOMAIN
        or entry.state is not ConfigEntryState.LOADED
    ):
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="rhythm_not_found"
        )
    return entry.runtime_data


async def _get_schedule(call: ServiceCall) -> ServiceResponse:
    coordinator = _coordinator(call)
    first: date = call.data.get(ATTR_START_DATE) or dt_util.now().date()
    days: list[Any] = []
    for day, times in await coordinator.async_schedule(first, call.data[ATTR_DAYS]):
        item: dict[str, Any] = {"date": day.isoformat()}
        for kind, resolution in times.items():
            moment = resolution.moment
            item[kind.value] = {
                "datetime": moment.isoformat() if moment else None,
                **describe(resolution, detailed=True),
            }
        days.append(item)
    return {"rhythm": coordinator.config_entry.title, "days": days}


async def _set_override(call: ServiceCall) -> None:
    coordinator = _coordinator(call)
    day: date = call.data[ATTR_DATE]
    await call.hass.data[HUB].async_set_override(
        coordinator.config_entry.entry_id,
        day,
        {kind: call.data[kind.value] for kind in Kind if kind.value in call.data},
    )


async def _clear_override(call: ServiceCall) -> None:
    coordinator = _coordinator(call)
    await call.hass.data[HUB].async_clear_override(
        coordinator.config_entry.entry_id, call.data.get(ATTR_DATE)
    )


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_SCHEDULE,
        _get_schedule,
        SCHEMA_GET,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SET_OVERRIDE, _set_override, SCHEMA_SET
    )
    hass.services.async_register(
        DOMAIN, SERVICE_CLEAR_OVERRIDE, _clear_override, SCHEMA_CLEAR
    )
