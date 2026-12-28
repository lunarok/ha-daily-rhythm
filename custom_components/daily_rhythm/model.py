"""Turn config entries into engine objects."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import date, time, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import (
    CALENDAR_EVENT,
    CONF_ANY_DAY,
    CONF_BED,
    CONF_BED_DEFAULT,
    CONF_CALENDAR_ENTITY,
    CONF_CALENDAR_IS,
    CONF_CALENDAR_TITLE,
    CONF_COMBINE,
    CONF_DATE_FROM,
    CONF_DATE_TO,
    CONF_EVALUATED_DAY,
    CONF_EVENT_TITLE,
    CONF_MATCH,
    CONF_NOT_AFTER,
    CONF_NOT_BEFORE,
    CONF_OFFSET,
    CONF_ORDER,
    CONF_PARENT,
    CONF_STATE_ATTRIBUTE,
    CONF_STATE_ATTRIBUTE_TOMORROW,
    CONF_STATE_ENTITY,
    CONF_STATE_VALUE,
    CONF_TIME,
    CONF_TIME_ENTITIES,
    CONF_WAKE,
    CONF_WAKE_DEFAULT,
    CONF_WEEKDAYS,
    CONF_WORKDAY_ENTITY,
    CONF_WORKDAY_IS,
    DOMAIN,
    MATCH_ANY,
    NEXT_DAY,
    SUBENTRY_RULE,
    WEEKDAYS,
    WORKDAY_ON,
)
from .engine import Combine, Conditions, Kind, Rhythm, Rule, TimeSpec

type Overrides = dict[date, dict[Kind, time]]

SECTIONS = {Kind.WAKE: CONF_WAKE, Kind.BED: CONF_BED}
DEFAULTS = {Kind.WAKE: CONF_WAKE_DEFAULT, Kind.BED: CONF_BED_DEFAULT}


def entry_chain(hass: HomeAssistant, entry: ConfigEntry) -> list[ConfigEntry]:
    """Return a rhythm followed by its ancestors."""
    chain = [entry]
    while parent_id := chain[-1].data.get(CONF_PARENT):
        parent = hass.config_entries.async_get_entry(parent_id)
        if parent is None or parent.domain != DOMAIN or parent in chain:
            break
        chain.append(parent)
    return chain


def rule_data(entry: ConfigEntry) -> Iterator[tuple[str, Mapping[str, Any]]]:
    """Yield the name and data of each rule."""
    for subentry in entry.subentries.values():
        if subentry.subentry_type == SUBENTRY_RULE:
            yield subentry.title, subentry.data


def rule_entities(entry: ConfigEntry) -> set[str]:
    """Return the entities read by the rules of a rhythm."""
    entities: set[str] = set()
    for _, data in rule_data(entry):
        for key in (CONF_WORKDAY_ENTITY, CONF_CALENDAR_ENTITY, CONF_STATE_ENTITY):
            if entity := data.get(key):
                entities.add(entity)
        for section in SECTIONS.values():
            entities.update(data.get(section, {}).get(CONF_TIME_ENTITIES, []))
    return entities


def workday_entities(entry: ConfigEntry) -> set[str]:
    """Return the Workday entities used by a rhythm."""
    return {
        entity
        for _, data in rule_data(entry)
        if (entity := data.get(CONF_WORKDAY_ENTITY))
    }


def _build_spec(data: Mapping[str, Any]) -> TimeSpec:
    def as_time(key: str) -> time | None:
        return time.fromisoformat(value) if (value := data.get(key)) else None

    return TimeSpec(
        fixed=as_time(CONF_TIME),
        entities=tuple(data.get(CONF_TIME_ENTITIES, [])),
        offset=timedelta(minutes=data.get(CONF_OFFSET, 0)),
        event_title=data.get(CONF_EVENT_TITLE, ""),
        any_day=data.get(CONF_ANY_DAY, False),
        combine=Combine(data.get(CONF_COMBINE, Combine.FIRST)),
        not_before=as_time(CONF_NOT_BEFORE),
        not_after=as_time(CONF_NOT_AFTER),
    )


def _build_rule(name: str, data: Mapping[str, Any]) -> Rule:
    def as_date(key: str) -> date | None:
        return date.fromisoformat(value) if (value := data.get(key)) else None

    return Rule(
        name=name,
        order=int(data[CONF_ORDER]),
        conditions=Conditions(
            match_any=data.get(CONF_MATCH) == MATCH_ANY,
            weekdays=frozenset(
                WEEKDAYS.index(day) for day in data.get(CONF_WEEKDAYS, [])
            ),
            workday_entity=data.get(CONF_WORKDAY_ENTITY),
            workday=data.get(CONF_WORKDAY_IS, WORKDAY_ON) == WORKDAY_ON,
            calendar_entity=data.get(CONF_CALENDAR_ENTITY),
            calendar_event=data.get(CONF_CALENDAR_IS, CALENDAR_EVENT) == CALENDAR_EVENT,
            calendar_title=data.get(CONF_CALENDAR_TITLE, ""),
            date_from=as_date(CONF_DATE_FROM),
            date_to=as_date(CONF_DATE_TO),
            state_entity=data.get(CONF_STATE_ENTITY),
            state_value=data.get(CONF_STATE_VALUE, ""),
            state_attribute=data.get(CONF_STATE_ATTRIBUTE),
            state_attribute_tomorrow=data.get(CONF_STATE_ATTRIBUTE_TOMORROW),
        ),
        times={
            kind: _build_spec(data[section])
            for kind, section in SECTIONS.items()
            if section in data
        },
        bed_looks_at_next_day=data.get(CONF_BED, {}).get(CONF_EVALUATED_DAY)
        == NEXT_DAY,
    )


def build_rhythm(
    chain: list[ConfigEntry], overrides: Mapping[str, Overrides]
) -> Rhythm:
    """Build a rhythm and its ancestors."""
    rhythm: Rhythm | None = None
    for entry in reversed(chain):
        rhythm = Rhythm(
            name=entry.title,
            defaults={
                kind: time.fromisoformat(value)
                for kind, key in DEFAULTS.items()
                if (value := entry.data.get(key))
            },
            rules=tuple(_build_rule(name, data) for name, data in rule_data(entry)),
            overrides=overrides.get(entry.entry_id, {}),
            parent=rhythm,
        )
    assert rhythm is not None
    return rhythm
