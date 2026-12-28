"""Rule engine. Pure Python: nothing here depends on Home Assistant."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from enum import StrEnum
import re
from typing import Any

NOON = time(12)
ONE_DAY = timedelta(days=1)
_TIME = re.compile(r"^\d{1,2}:\d{2}(:\d{2})?$")
_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")


class Kind(StrEnum):
    """The two moments of a day."""

    WAKE = "wake"
    BED = "bed"


class Reason(StrEnum):
    """Why a time was chosen."""

    OVERRIDE = "override"
    RULE = "rule"
    DEFAULT = "default"


class Problem(StrEnum):
    """Why a rule was skipped although it could have applied."""

    CONDITION_UNAVAILABLE = "condition_unavailable"
    TIME_UNAVAILABLE = "time_unavailable"
    # Everything was read, but nothing gives a time for that day.
    NO_TIME = "no_time"


@dataclass(frozen=True, slots=True)
class Event:
    """A calendar event. All-day events run from midnight to midnight."""

    start: datetime
    end: datetime
    title: str = ""
    all_day: bool = False


@dataclass(frozen=True, slots=True)
class EntityValue:
    """State and attributes of an entity."""

    state: str
    attributes: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TimeSpec:
    """A fixed time, or a time read from entities and shifted."""

    fixed: time | None = None
    entities: tuple[str, ...] = ()
    offset: timedelta = timedelta()
    event_title: str = ""
    any_day: bool = False


@dataclass(frozen=True, slots=True)
class Conditions:
    """Conditions of a rule. Unset ones are ignored."""

    match_any: bool = False
    weekdays: frozenset[int] = frozenset()
    workday_entity: str | None = None
    workday: bool = True
    calendar_entity: str | None = None
    calendar_event: bool = True
    calendar_title: str = ""
    date_from: date | None = None
    date_to: date | None = None
    state_entity: str | None = None
    state_value: str = ""
    state_attribute: str | None = None
    state_attribute_tomorrow: str | None = None


@dataclass(frozen=True, slots=True)
class Rule:
    """A rule: conditions, and the times they give."""

    name: str
    order: int = 0
    conditions: Conditions = Conditions()
    times: Mapping[Kind, TimeSpec] = field(default_factory=dict)
    bed_looks_at_next_day: bool = False


@dataclass(frozen=True, slots=True)
class Rhythm:
    """A rhythm, with the parent it completes."""

    name: str
    defaults: Mapping[Kind, time] = field(default_factory=dict)
    rules: tuple[Rule, ...] = ()
    overrides: Mapping[date, Mapping[Kind, time]] = field(default_factory=dict)
    parent: Rhythm | None = None


@dataclass(slots=True)
class Snapshot:
    """Everything the rules read, collected before they are evaluated."""

    now: datetime
    tz: tzinfo
    workdays: Mapping[str, Mapping[date, bool]] = field(default_factory=dict)
    calendars: Mapping[str, list[Event]] = field(default_factory=dict)
    entities: Mapping[str, EntityValue] = field(default_factory=dict)
    # Moments already reached that an entity no longer shows.
    reached: Mapping[str, Mapping[date, datetime]] = field(default_factory=dict)

    @property
    def today(self) -> date:
        """Local date."""
        return self.now.astimezone(self.tz).date()


@dataclass(frozen=True, slots=True)
class Skipped:
    """A rule that could not be evaluated."""

    rule: str
    problem: Problem


@dataclass(frozen=True, slots=True)
class Resolution:
    """The time found for one day, and where it comes from."""

    moment: datetime | None
    reason: Reason | None = None
    rule: str | None = None
    rhythm: str | None = None
    skipped: tuple[Skipped, ...] = ()

    @property
    def reliable(self) -> bool:
        """Whether everything the rules needed could be read."""
        return all(item.problem is Problem.NO_TIME for item in self.skipped)


def parse_value(value: str, tz: tzinfo) -> time | datetime | None:
    """Read a time of day or a moment from the state of an entity."""
    try:
        if _TIME.match(value):
            return time(*(int(part) for part in value.split(":")))
        if _DATETIME.match(value):
            moment = datetime.fromisoformat(value)
            return moment if moment.tzinfo else moment.replace(tzinfo=tz)
    except ValueError:
        pass
    return None


def canonical(value: Any) -> str:
    """Compare states and attributes alike: true is on, false is off."""
    text = str(value).strip().casefold()
    return {"true": "on", "false": "off"}.get(text, text)


def place(kind: Kind, day: date, value: time, tz: tzinfo) -> datetime:
    """Put a time of day on a day. A bedtime before noon is past midnight."""
    if kind is Kind.BED and value < NOON:
        day += ONE_DAY
    # The round trip moves a time skipped by a clock change to a real one.
    local = datetime.combine(day, value, tz)
    return local.astimezone(UTC).astimezone(tz)


def _shift(moment: datetime, offset: timedelta, tz: tzinfo) -> datetime:
    return (moment.astimezone(UTC) + offset).astimezone(tz)


def _check_conditions(
    conditions: Conditions, day: date, snapshot: Snapshot
) -> tuple[bool, bool]:
    """Return whether the conditions are met and whether one was unreadable."""
    results: list[bool | None] = []

    if conditions.weekdays:
        results.append(day.weekday() in conditions.weekdays)

    if conditions.date_from or conditions.date_to:
        results.append(
            (conditions.date_from is None or day >= conditions.date_from)
            and (conditions.date_to is None or day <= conditions.date_to)
        )

    if entity := conditions.workday_entity:
        workday = snapshot.workdays.get(entity, {}).get(day)
        results.append(None if workday is None else workday is conditions.workday)

    if entity := conditions.calendar_entity:
        events = snapshot.calendars.get(entity)
        if events is None:
            results.append(None)
        else:
            start = datetime.combine(day, time(), snapshot.tz)
            end = datetime.combine(day + ONE_DAY, time(), snapshot.tz)
            title = conditions.calendar_title.casefold()
            found = any(
                event.start < end
                and (event.end > start or event.start == event.end >= start)
                and title in event.title.casefold()
                for event in events
            )
            results.append(found is conditions.calendar_event)

    if conditions.state_entity:
        results.append(_check_state(conditions, day, snapshot))

    if not results:
        return True, False
    unreadable = None in results
    if conditions.match_any:
        met = any(results)
        return met, unreadable and not met
    # A condition that is not met settles it, whatever the unreadable ones say.
    return all(results), unreadable and False not in results


def _check_state(conditions: Conditions, day: date, snapshot: Snapshot) -> bool | None:
    """Check a state, known only for today, or tomorrow through an attribute."""
    value = snapshot.entities.get(conditions.state_entity or "")
    if value is None:
        return None
    current: Any
    if day == snapshot.today:
        current = (
            value.attributes.get(conditions.state_attribute)
            if conditions.state_attribute
            else value.state
        )
    elif day == snapshot.today + ONE_DAY and conditions.state_attribute_tomorrow:
        current = value.attributes.get(conditions.state_attribute_tomorrow)
    else:
        return False
    if current is None:
        return None
    return canonical(current) == canonical(conditions.state_value)


def _belongs(moment: datetime, kind: Kind, day: date, next_day: bool) -> bool:
    """Tell whether a moment read from an entity is about the evaluated day."""
    if kind is Kind.BED and not next_day:
        # The evening of a day runs until noon of the following one.
        moment = moment.replace(tzinfo=None) - timedelta(hours=12)
        return moment.date() == day
    return moment.date() == (day + ONE_DAY if next_day else day)


def _resolve_time(
    spec: TimeSpec, kind: Kind, day: date, next_day: bool, snapshot: Snapshot
) -> datetime | Problem:
    """Turn a time specification into a moment for a day."""
    tz = snapshot.tz
    if spec.fixed is not None:
        return place(kind, day, spec.fixed, tz)

    other_day: time | None = None
    problem = Problem.NO_TIME
    for entity in spec.entities:
        if entity in snapshot.calendars:
            title = spec.event_title.casefold()
            starts = [
                event.start.astimezone(tz)
                for event in snapshot.calendars[entity]
                if not event.all_day and title in event.title.casefold()
            ]
            starts = [s for s in starts if _belongs(s, kind, day, next_day)]
            if starts:
                return _shift(min(starts), spec.offset, tz)
            continue

        if (value := snapshot.entities.get(entity)) is None:
            problem = Problem.TIME_UNAVAILABLE
            continue
        parsed = parse_value(value.state, tz)
        if isinstance(parsed, time):
            return _shift(place(kind, day, parsed, tz), spec.offset, tz)
        moments = list(snapshot.reached.get(entity, {}).values())
        if parsed is not None:
            moments.insert(0, parsed)
            if other_day is None:
                other_day = parsed.astimezone(tz).time().replace(tzinfo=None)
        for moment in moments:
            local = moment.astimezone(tz)
            if _belongs(local, kind, day, next_day):
                return _shift(local, spec.offset, tz)

    if spec.any_day and other_day is not None:
        return _shift(place(kind, day, other_day, tz), spec.offset, tz)
    return problem


def resolve(rhythm: Rhythm, kind: Kind, day: date, snapshot: Snapshot) -> Resolution:
    """Find the time of a day.

    Order: override, rules, default, then the same for the parent.
    """
    skipped: list[Skipped] = []
    current: Rhythm | None = rhythm
    while current is not None:
        override = current.overrides.get(day, {}).get(kind)
        if override is not None:
            return Resolution(
                place(kind, day, override, snapshot.tz),
                Reason.OVERRIDE,
                None,
                current.name,
                tuple(skipped),
            )

        for rule in sorted(current.rules, key=lambda item: item.order):
            if (spec := rule.times.get(kind)) is None:
                continue
            next_day = kind is Kind.BED and rule.bed_looks_at_next_day
            met, unreadable = _check_conditions(
                rule.conditions, day + ONE_DAY if next_day else day, snapshot
            )
            if unreadable:
                skipped.append(Skipped(rule.name, Problem.CONDITION_UNAVAILABLE))
            if not met:
                continue
            moment = _resolve_time(spec, kind, day, next_day, snapshot)
            if isinstance(moment, Problem):
                skipped.append(Skipped(rule.name, moment))
                continue
            return Resolution(
                moment, Reason.RULE, rule.name, current.name, tuple(skipped)
            )

        if (default := current.defaults.get(kind)) is not None:
            return Resolution(
                place(kind, day, default, snapshot.tz),
                Reason.DEFAULT,
                None,
                current.name,
                tuple(skipped),
            )
        current = current.parent

    return Resolution(None, skipped=tuple(skipped))
