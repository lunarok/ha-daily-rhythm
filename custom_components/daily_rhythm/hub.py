"""Data shared by all rhythms: overrides and calendar events."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.calendar import DOMAIN as CALENDAR_DOMAIN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN, UPDATE_INTERVAL
from .engine import Event, Kind
from .model import Overrides, entry_chain

if TYPE_CHECKING:
    from .coordinator import RhythmCoordinator

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
HUB: HassKey[Hub] = HassKey(DOMAIN)


class Hub:
    """Overrides, calendar cache and links between rhythms."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the hub."""
        self.hass = hass
        self.coordinators: dict[str, RhythmCoordinator] = {}
        self.overrides: dict[str, Overrides] = {}
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, DOMAIN)
        self._calendars: dict[
            str, tuple[datetime, datetime, datetime, list[Event]]
        ] = {}

    async def async_load(self) -> None:
        """Load the overrides."""
        for entry_id, days in (await self._store.async_load() or {}).items():
            self.overrides[entry_id] = {
                date.fromisoformat(day): {
                    Kind(kind): time.fromisoformat(value)
                    for kind, value in times.items()
                }
                for day, times in days.items()
            }

    async def _async_save(self) -> None:
        # Yesterday is kept: its night may not be over.
        oldest = dt_util.now().date() - timedelta(days=1)
        self.overrides = {
            entry_id: kept
            for entry_id, days in self.overrides.items()
            if (kept := {day: times for day, times in days.items() if day >= oldest})
        }
        await self._store.async_save(
            {
                entry_id: {
                    day.isoformat(): {
                        kind.value: value.isoformat() for kind, value in times.items()
                    }
                    for day, times in days.items()
                }
                for entry_id, days in self.overrides.items()
            }
        )

    async def async_set_override(
        self, entry_id: str, day: date, times: dict[Kind, time]
    ) -> None:
        """Set the times of a day, over all rules."""
        self.overrides.setdefault(entry_id, {}).setdefault(day, {}).update(times)
        await self._async_save()
        await self.async_refresh_family(entry_id)

    async def async_clear_override(self, entry_id: str, day: date | None) -> None:
        """Clear the override of a day, or all of them."""
        if day is None:
            self.overrides.pop(entry_id, None)
        else:
            self.overrides.get(entry_id, {}).pop(day, None)
        await self._async_save()
        await self.async_refresh_family(entry_id)

    async def async_remove(self, entry_id: str) -> None:
        """Forget a deleted rhythm."""
        if self.overrides.pop(entry_id, None) is not None:
            await self._async_save()

    async def async_refresh_family(
        self, entry_id: str, include_self: bool = True
    ) -> None:
        """Refresh a rhythm and those that inherit from it."""
        for coordinator in list(self.coordinators.values()):
            entry = coordinator.config_entry
            if entry.entry_id == entry_id and not include_self:
                continue
            if any(item.entry_id == entry_id for item in entry_chain(self.hass, entry)):
                coordinator.forget()
                await coordinator.async_refresh()

    @callback
    def invalidate_calendar(self, entity_id: str) -> None:
        """Read a calendar again next time, keeping its events as a fallback."""
        if cached := self._calendars.get(entity_id):
            self._calendars[entity_id] = (dt_util.utc_from_timestamp(0), *cached[1:])

    async def async_get_events(
        self, entity_id: str, start: datetime, end: datetime
    ) -> list[Event] | None:
        """Return the events of a calendar, or None if it cannot be read."""
        now = dt_util.utcnow()
        cached = self._calendars.get(entity_id)
        covered = cached is not None and cached[1] <= start and cached[2] >= end
        if cached and covered and now - cached[0] < UPDATE_INTERVAL * 0.9:
            return cached[3]

        try:
            response = await self.hass.services.async_call(
                CALENDAR_DOMAIN,
                "get_events",
                {
                    "entity_id": entity_id,
                    "start_date_time": start.isoformat(),
                    "end_date_time": end.isoformat(),
                },
                blocking=True,
                return_response=True,
            )
            events = [
                _parse_event(item)
                for item in response[entity_id]["events"]  # type: ignore[index, call-overload, union-attr]
            ]
        except Exception as err:  # noqa: BLE001 - calendars raise anything
            _LOGGER.debug("Cannot read %s: %s", entity_id, err)
            return cached[3] if cached and covered else None
        self._calendars[entity_id] = (now, start, end, events)
        return events


def _parse_event(item: dict[str, Any]) -> Event:
    all_day = len(item["start"]) == 10
    if all_day:
        start = dt_util.start_of_local_day(date.fromisoformat(item["start"]))
        end = dt_util.start_of_local_day(date.fromisoformat(item["end"]))
    else:
        start, end = (
            dt_util.as_local(datetime.fromisoformat(item[key]))
            for key in ("start", "end")
        )
    return Event(start, end, item.get("summary") or "", all_day)
