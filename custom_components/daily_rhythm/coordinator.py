"""Compute the times of a rhythm and keep them up to date."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import logging

from homeassistant.components.calendar import DOMAIN as CALENDAR_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    Event as HassEvent,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import CONF_PARENT, DOMAIN, LOOKAHEAD_DAYS, ROLL_GRACE, UPDATE_INTERVAL
from .engine import (
    EntityValue,
    Event,
    Kind,
    Resolution,
    Rhythm,
    Snapshot,
    parse_value,
    resolve,
)
from .hub import Hub
from .model import build_rhythm, entry_chain, rule_entities, workday_entities

_LOGGER = logging.getLogger(__name__)
ONE_DAY = timedelta(days=1)
WORKDAY_DOMAIN = "workday"

type RhythmConfigEntry = ConfigEntry[RhythmCoordinator]


@dataclass(frozen=True, slots=True)
class RhythmData:
    """What the entities show."""

    upcoming: dict[Kind, Resolution]
    night: bool | None

    @property
    def next_change(self) -> Resolution | None:
        """The next moment, wake-up or bedtime."""
        known = [item for item in self.upcoming.values() if item.moment]
        return min(known, key=lambda item: item.moment, default=None)  # type: ignore[arg-type, return-value]


class RhythmCoordinator(DataUpdateCoordinator[RhythmData]):
    """Coordinator of one rhythm."""

    config_entry: RhythmConfigEntry

    def __init__(self, hass: HomeAssistant, entry: RhythmConfigEntry, hub: Hub) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=UPDATE_INTERVAL,
        )
        self.hub = hub
        self._tracked: set[str] = set()
        self._unsub_states: CALLBACK_TYPE | None = None
        self._unsub_boundary: CALLBACK_TYPE | None = None
        # Times already reached do not move when their source changes later.
        self._settled: dict[tuple[Kind, date], Resolution] = {}
        self._last_moments: dict[str, datetime] = {}
        self._reached: dict[str, dict[date, datetime]] = {}

    @callback
    def async_start(self) -> None:
        """Follow Home Assistant start, and clean up on unload."""
        self.config_entry.async_on_unload(self._async_stop)

        async def _started(_: HomeAssistant) -> None:
            await self.async_refresh()
            self._update_issues()

        self.config_entry.async_on_unload(async_at_started(self.hass, _started))

    @callback
    def _async_stop(self) -> None:
        for unsub in (self._unsub_states, self._unsub_boundary):
            if unsub:
                unsub()
        self._unsub_states = self._unsub_boundary = None
        self._tracked = set()

    @callback
    def forget(self) -> None:
        """Compute again even the times already reached."""
        self._settled.clear()

    @property
    def rhythm(self) -> Rhythm:
        """The rhythm, with its ancestors."""
        return build_rhythm(
            entry_chain(self.hass, self.config_entry), self.hub.overrides
        )

    async def async_snapshot(self, first: date, last: date) -> Snapshot:
        """Collect what the rules read for a range of days."""
        chain = entry_chain(self.hass, self.config_entry)
        workdays = set().union(*(workday_entities(entry) for entry in chain))
        others = set().union(*(rule_entities(entry) for entry in chain))
        snapshot = Snapshot(dt_util.now(), dt_util.get_default_time_zone())
        # A bedtime may look at the next day.
        last += ONE_DAY

        entities: dict[str, EntityValue] = {}
        for entity_id in others:
            state = self.hass.states.get(entity_id)
            if state and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                entities[entity_id] = EntityValue(state.state, state.attributes)
        snapshot.entities = entities

        calendars: dict[str, list[Event]] = {}
        for entity_id in others:
            if entity_id.startswith(f"{CALENDAR_DOMAIN}.") and entity_id in entities:
                events = await self.hub.async_get_events(
                    entity_id,
                    dt_util.start_of_local_day(first),
                    dt_util.start_of_local_day(last + ONE_DAY),
                )
                if events is not None:
                    calendars[entity_id] = events
        for entity_id in list(entities):
            if (
                entity_id.startswith(f"{CALENDAR_DOMAIN}.")
                and entity_id not in calendars
            ):
                # Do not read "on" or "off" as a time when the events are missing.
                del entities[entity_id]
        snapshot.calendars = calendars

        snapshot.workdays = {
            entity_id: await self._async_workdays(entity_id, first, last)
            for entity_id in workdays
            if entity_id in entities
        }
        self._remember_moments(snapshot)
        snapshot.reached = self._reached
        return snapshot

    async def _async_workdays(
        self, entity_id: str, first: date, last: date
    ) -> dict[date, bool]:
        """Ask the Workday integration about each day."""
        result: dict[date, bool] = {}
        day = first
        while day <= last:
            try:
                response = await self.hass.services.async_call(
                    WORKDAY_DOMAIN,
                    "check_date",
                    {"entity_id": entity_id, "check_date": day.isoformat()},
                    blocking=True,
                    return_response=True,
                )
                result[day] = bool(response[entity_id]["workday"])  # type: ignore[index, call-overload]
            except (HomeAssistantError, KeyError, TypeError) as err:
                _LOGGER.debug("Cannot check %s with %s: %s", day, entity_id, err)
                break
            day += ONE_DAY
        return result

    @callback
    def _remember_moments(self, snapshot: Snapshot) -> None:
        """Keep the moments reached by entities that then show the next one."""
        oldest = snapshot.today - ONE_DAY
        for entity_id, value in snapshot.entities.items():
            moment = parse_value(value.state, snapshot.tz)
            if not isinstance(moment, datetime):
                continue
            previous = self._last_moments.get(entity_id)
            if previous and moment > previous and previous <= snapshot.now:
                day = previous.astimezone(snapshot.tz).date()
                self._reached.setdefault(entity_id, {})[day] = previous
            self._last_moments[entity_id] = moment
        self._reached = {
            entity_id: {day: item for day, item in days.items() if day >= oldest}
            for entity_id, days in self._reached.items()
        }

    async def _async_update_data(self) -> RhythmData:
        today = dt_util.now().date()
        yesterday = today - ONE_DAY
        last = today + timedelta(days=LOOKAHEAD_DAYS)
        snapshot = await self.async_snapshot(yesterday, last)
        now = snapshot.now
        rhythm = self.rhythm

        days = [yesterday + timedelta(days=i) for i in range(LOOKAHEAD_DAYS + 2)]
        times = {
            (kind, day): self._settle(rhythm, kind, day, snapshot)
            for kind in Kind
            for day in days
        }
        self._settled = {
            key: item for key, item in self._settled.items() if key[1] >= yesterday
        }

        upcoming: dict[Kind, Resolution] = {}
        for kind in Kind:
            coming = [
                item
                for day in days
                if (item := times[kind, day]).moment and item.moment > now - ROLL_GRACE
            ]
            upcoming[kind] = min(
                coming,
                key=lambda item: item.moment,  # type: ignore[arg-type, return-value]
                default=times[kind, today],
            )

        nights = [
            (times[Kind.BED, day].moment, times[Kind.WAKE, day + ONE_DAY].moment)
            for day in (yesterday, today)
        ]
        night = (
            None
            if any(bed is None or wake is None for bed, wake in nights)
            else any(bed <= now < wake for bed, wake in nights)  # type: ignore[operator]
        )

        self._track(self._all_entities())
        self._schedule_boundary(
            now, [item.moment for item in times.values() if item.moment]
        )
        return RhythmData(upcoming, night)

    def _settle(
        self, rhythm: Rhythm, kind: Kind, day: date, snapshot: Snapshot
    ) -> Resolution:
        """Resolve a time, unless it has already been reached."""
        key = (kind, day)
        settled = self._settled.get(key)
        # Once its day is over, a bedtime past midnight does not move either.
        if (
            settled
            and settled.moment
            and (settled.moment <= snapshot.now or day < snapshot.today)
        ):
            return settled
        resolution = resolve(rhythm, kind, day, snapshot)
        if day == snapshot.today and self.hass.is_running and resolution.reliable:
            self._settled[key] = resolution
        return resolution

    def _all_entities(self) -> set[str]:
        return set().union(
            *(
                rule_entities(entry)
                for entry in entry_chain(self.hass, self.config_entry)
            )
        )

    @callback
    def _track(self, entities: set[str]) -> None:
        if entities == self._tracked:
            return
        if self._unsub_states:
            self._unsub_states()
            self._unsub_states = None
        self._tracked = entities
        if entities:
            self._unsub_states = async_track_state_change_event(
                self.hass, entities, self._handle_state
            )

    @callback
    def _handle_state(self, event: HassEvent[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        if entity_id.startswith(f"{CALENDAR_DOMAIN}."):
            self.hub.invalidate_calendar(entity_id)
        self.config_entry.async_create_task(
            self.hass, self.async_request_refresh(), "daily_rhythm refresh"
        )

    @callback
    def _schedule_boundary(self, now: datetime, moments: list[datetime]) -> None:
        """Compute again at midnight and when a time is reached."""
        if self._unsub_boundary:
            self._unsub_boundary()
        boundaries = [dt_util.start_of_local_day(now.date() + ONE_DAY)]
        for moment in moments:
            boundaries += [moment, moment + ROLL_GRACE]
        self._unsub_boundary = async_track_point_in_utc_time(
            self.hass,
            self._handle_boundary,
            min(item for item in boundaries if item > now),
        )

    async def _handle_boundary(self, _: datetime) -> None:
        self._unsub_boundary = None
        await self.async_refresh()

    @callback
    def _update_issues(self) -> None:
        """Report what the configuration refers to and no longer exists."""
        entry = self.config_entry
        registry = er.async_get(self.hass)
        missing = sorted(
            entity_id
            for entity_id in rule_entities(entry)
            if self.hass.states.get(entity_id) is None
            and registry.async_get(entity_id) is None
        )
        parent = entry.data.get(CONF_PARENT)
        lost = bool(parent) and self.hass.config_entries.async_get_entry(parent) is None
        for key, active, placeholders in (
            ("missing_entities", bool(missing), {"entities": ", ".join(missing)}),
            ("missing_parent", lost, {}),
        ):
            issue_id = f"{key}_{entry.entry_id}"
            if active:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    issue_id,
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=key,
                    translation_placeholders={"rhythm": entry.title, **placeholders},
                )
            else:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    async def async_parent_removed(self, entry_id: str) -> None:
        """Compute again without a parent that has just been deleted."""
        if self.config_entry.data.get(CONF_PARENT) == entry_id:
            self.forget()
            await self.async_refresh()
            self._update_issues()

    async def async_schedule(
        self, first: date, days: int
    ) -> list[tuple[date, dict[Kind, Resolution]]]:
        """Return the times of a range of days."""
        last = first + timedelta(days=days - 1)
        snapshot = await self.async_snapshot(first, last)
        rhythm = self.rhythm
        return [
            (day, {kind: resolve(rhythm, kind, day, snapshot) for kind in Kind})
            for day in (first + timedelta(days=i) for i in range(days))
        ]


def _clock(moment: datetime | None) -> str | None:
    return moment.strftime("%H:%M") if moment else None


def describe_source(resolution: Resolution) -> dict[str, object]:
    """Describe which source gave a time, and the limit applied if any."""
    result: dict[str, object] = {"source": resolution.source}
    if resolution.bounded:
        result["bounded"] = resolution.bounded.value
    return result


def describe(resolution: Resolution, *, detailed: bool = False) -> dict[str, object]:
    """Describe a time for attributes and responses."""
    result = {
        "time": _clock(resolution.moment),
        "reason": resolution.reason.value if resolution.reason else None,
        "rule": resolution.rule,
        "rhythm": resolution.rhythm,
        **describe_source(resolution),
        "skipped_rules": [
            {"rule": item.rule, "problem": item.problem.value}
            for item in resolution.skipped
        ],
    }
    if detailed and resolution.candidates:
        result["candidates"] = [
            {"source": item.source, "time": _clock(item.moment)}
            for item in resolution.candidates
        ]
    return result
