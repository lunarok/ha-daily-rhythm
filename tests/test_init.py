"""Tests of the integration in Home Assistant."""

from datetime import datetime, timedelta
from types import MappingProxyType
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.daily_rhythm.const import DOMAIN
from custom_components.daily_rhythm.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component

TZ = ZoneInfo("Europe/Paris")
START = datetime(2026, 6, 1, 10, tzinfo=TZ)  # A Monday.
CALENDAR = "calendar.lessons"


@pytest.fixture(autouse=True)
def _now(freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(START)


def rule(title: str, **data) -> ConfigSubentry:
    """Return a rule."""
    return ConfigSubentry(
        data=MappingProxyType({"order": 10, "match": "all", **data}),
        subentry_type="rule",
        title=title,
        unique_id=None,
    )


async def add_rhythm(hass, title="Home", rules=(), **data) -> MockConfigEntry:
    """Set up a rhythm."""
    if "parent" not in data:
        data = {"wake_default": "07:00:00", "bed_default": "22:30:00", **data}
    entry = MockConfigEntry(domain=DOMAIN, title=title, data=data)
    entry.add_to_hass(hass)
    for item in rules:
        hass.config_entries.async_add_subentry(entry, item)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def go_to(hass, freezer, moment: datetime) -> None:
    """Move the clock."""
    freezer.move_to(moment)
    async_fire_time_changed(hass, moment)
    await hass.async_block_till_done(wait_background_tasks=True)


def local(hass, entity_id: str) -> str:
    """Return the local time shown by a sensor."""
    value = datetime.fromisoformat(hass.states.get(entity_id).state)
    return value.astimezone(TZ).strftime("%d %H:%M")


def fake_calendar(hass, events) -> list:
    """Provide a calendar whose events can be changed."""
    hass.states.async_set(CALENDAR, "off")
    calls = []

    async def get_events(call):
        calls.append(call)
        if isinstance(events, list):
            return {CALENDAR: {"events": events}}
        raise events

    hass.services.async_register(
        "calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY
    )
    return calls


async def test_entities(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """The entities follow the day."""
    entry = await add_rhythm(hass)
    assert (
        len(er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)) == 4
    )
    assert local(hass, "sensor.home_wake_up") == "02 07:00"
    assert local(hass, "sensor.home_bedtime") == "01 22:30"
    assert hass.states.get("binary_sensor.home_night").state == "off"
    assert hass.states.get("sensor.home_rule_in_effect").state == "default"
    assert hass.states.get("sensor.home_wake_up").attributes["time"] == "07:00"

    await go_to(hass, freezer, START.replace(hour=22, minute=30))
    assert hass.states.get("binary_sensor.home_night").state == "on"
    # Time triggers that follow the sensor can still fire.
    assert local(hass, "sensor.home_bedtime") == "01 22:30"
    await go_to(hass, freezer, START.replace(hour=22, minute=30, second=6))
    assert local(hass, "sensor.home_bedtime") == "02 22:30"

    await go_to(hass, freezer, datetime(2026, 6, 2, 0, 0, 1, tzinfo=TZ))
    assert hass.states.get("binary_sensor.home_night").state == "on"
    await go_to(hass, freezer, datetime(2026, 6, 2, 7, tzinfo=TZ))
    assert hass.states.get("binary_sensor.home_night").state == "off"


async def test_time_trigger_fires(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """An automation can use the sensor as a time."""
    await add_rhythm(hass)
    fired = []
    hass.services.async_register("test", "fired", lambda call: fired.append(call))
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "trigger": {"platform": "time", "at": "sensor.home_bedtime"},
                "action": {"action": "test.fired"},
            }
        },
    )
    await hass.async_block_till_done()
    await go_to(hass, freezer, START.replace(hour=22, minute=30))
    await go_to(hass, freezer, START.replace(hour=22, minute=30, second=6))
    assert len(fired) == 1


async def test_state_change(hass: HomeAssistant) -> None:
    """A rule follows the entity it reads."""
    hass.states.async_set("input_boolean.guests", "off")
    await add_rhythm(
        hass,
        rules=[
            rule(
                "Guests",
                state_entity="input_boolean.guests",
                state_value="on",
                bed={"time": "23:45:00", "evaluated_day": "same_day"},
            )
        ],
    )
    assert local(hass, "sensor.home_bedtime") == "01 22:30"
    hass.states.async_set("input_boolean.guests", "on")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert local(hass, "sensor.home_bedtime") == "01 23:45"
    assert hass.states.get("sensor.home_rule_in_effect").state == "Guests"


async def test_reached_bedtime_does_not_move(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """The night goes on when the rule stops applying after midnight."""
    hass.states.async_set("input_boolean.early", "on")
    await add_rhythm(
        hass,
        bed_default="00:30:00",
        rules=[
            rule(
                "Early",
                state_entity="input_boolean.early",
                state_value="on",
                bed={"time": "21:00:00", "evaluated_day": "same_day"},
            )
        ],
    )
    await go_to(hass, freezer, START.replace(hour=21))
    assert hass.states.get("binary_sensor.home_night").state == "on"
    hass.states.async_set("input_boolean.early", "off")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("binary_sensor.home_night").state == "on"
    await go_to(hass, freezer, datetime(2026, 6, 2, 0, 0, 1, tzinfo=TZ))
    assert hass.states.get("binary_sensor.home_night").state == "on"


async def test_calendar_time(hass: HomeAssistant) -> None:
    """The wake-up follows the first event, and survives a calendar failure."""
    events = [
        {
            "start": "2026-06-02T08:30:00+02:00",
            "end": "2026-06-02T09:30:00+02:00",
            "summary": "History",
        }
    ]
    calls = fake_calendar(hass, events)
    entry = await add_rhythm(
        hass, rules=[rule("Lessons", wake={"time_entities": [CALENDAR], "offset": -60})]
    )
    assert local(hass, "sensor.home_wake_up") == "02 07:30"
    assert len(calls) == 1

    async def broken(call):
        raise RuntimeError("offline")

    hass.services.async_register(
        "calendar", "get_events", broken, supports_response=SupportsResponse.ONLY
    )
    hass.states.async_set(CALENDAR, "on")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert local(hass, "sensor.home_wake_up") == "02 07:30"


async def test_workday(hass: HomeAssistant) -> None:
    """The Workday integration answers for the days to come."""
    workday = MockConfigEntry(
        domain="workday",
        title="Workday",
        options={
            "name": "Workday",
            "country": "FR",
            "days_offset": 0,
            "workdays": ["mon", "tue", "wed", "thu", "fri"],
            "excludes": ["sat", "sun", "holiday"],
            "add_holidays": [],
            "remove_holidays": [],
            "language": "fr",
        },
    )
    workday.add_to_hass(hass)
    assert await hass.config_entries.async_setup(workday.entry_id)
    await hass.async_block_till_done()
    entry = await add_rhythm(
        hass,
        rules=[
            rule(
                "Day off",
                workday_entity="binary_sensor.workday",
                workday_is="day_off",
                wake={"time": "09:00:00"},
            ),
            rule(
                "School night",
                workday_entity="binary_sensor.workday",
                bed={"time": "21:00:00", "evaluated_day": "next_day"},
            ),
        ],
    )
    result = await hass.services.async_call(
        DOMAIN,
        "get_schedule",
        {"config_entry_id": entry.entry_id, "start_date": "2026-07-10", "days": 5},
        blocking=True,
        return_response=True,
    )
    # Friday to Tuesday, the 14th being a public holiday.
    assert [day["wake"]["time"] for day in result["days"]] == [
        "07:00",
        "09:00",
        "09:00",
        "07:00",
        "09:00",
    ]
    assert [day["bed"]["time"] for day in result["days"]] == [
        "22:30",
        "22:30",
        "21:00",
        "22:30",
        "21:00",
    ]


async def test_combined_schedule(hass: HomeAssistant) -> None:
    """The schedule explains each day, from a dated entity and a fixed time."""
    hass.states.async_set("sensor.dawn", "2026-06-02T05:10:00+02:00")
    wake = {
        "time": "07:00:00",
        "time_entities": ["sensor.dawn"],
        "combine": "earliest",
        "offset": 0,
        "not_before": "06:00:00",
    }
    entry = await add_rhythm(
        hass, rules=[rule("Dawn", wake={**wake, "any_day": False})]
    )
    other = await add_rhythm(
        hass, "Room", rules=[rule("Dawn", wake={**wake, "any_day": True})]
    )

    async def wakes(entry):
        result = await hass.services.async_call(
            DOMAIN,
            "get_schedule",
            {"config_entry_id": entry.entry_id, "start_date": "2026-06-02", "days": 3},
            blocking=True,
            return_response=True,
        )
        return [day["wake"] for day in result["days"]]

    first, second, _ = await wakes(entry)
    assert (first["time"], first["source"]) == ("06:00", "sensor.dawn")
    assert first["bounded"] == "not_before"
    assert first["candidates"] == [
        {"source": "time", "time": "07:00"},
        {"source": "sensor.dawn", "time": "05:10"},
    ]
    assert (second["time"], second["source"]) == ("07:00", "time")
    assert "bounded" not in second
    assert second["candidates"][1] == {"source": "sensor.dawn", "time": None}
    assert [day["source"] for day in await wakes(other)] == ["sensor.dawn"] * 3

    attributes = hass.states.get("sensor.home_wake_up").attributes
    assert attributes["source"] == "sensor.dawn"
    assert attributes["bounded"] == "not_before"
    assert "candidates" not in attributes
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["schedule"][1]["wake"]["candidates"] == first["candidates"]

    # The next change is the bedtime, given by the default time.
    state = hass.states.get("sensor.home_rule_in_effect")
    assert state.attributes["source"] is None
    assert "bounded" not in state.attributes


async def test_rule_sensor_source(hass: HomeAssistant) -> None:
    """The rule sensor tells where the next change comes from."""
    await add_rhythm(
        hass,
        rules=[
            rule(
                "Evening",
                bed={
                    "time": "23:00:00",
                    "not_after": "22:00:00",
                    "evaluated_day": "same_day",
                },
            )
        ],
    )
    state = hass.states.get("sensor.home_rule_in_effect")
    assert state.state == "Evening"
    assert state.attributes["source"] == "time"
    assert state.attributes["bounded"] == "not_after"


async def test_override_and_inheritance(hass: HomeAssistant, hass_storage) -> None:
    """An override of the parent reaches the child, and is stored."""
    parent = await add_rhythm(hass)
    await add_rhythm(hass, "Room", parent=parent.entry_id, bed_default="20:30:00")
    assert local(hass, "sensor.room_wake_up") == "02 07:00"
    assert local(hass, "sensor.room_bedtime") == "01 20:30"

    target = {"config_entry_id": parent.entry_id, "date": "2026-06-02"}
    await hass.services.async_call(
        DOMAIN, "set_override", {**target, "wake": "05:30"}, blocking=True
    )
    await hass.async_block_till_done()
    assert local(hass, "sensor.home_wake_up") == "02 05:30"
    assert local(hass, "sensor.room_wake_up") == "02 05:30"
    state = hass.states.get("sensor.room_wake_up")
    assert state.attributes["reason"] == "override"
    assert state.attributes["rhythm"] == "Home"
    assert hass_storage[DOMAIN]["data"][parent.entry_id] == {
        "2026-06-02": {"wake": "05:30:00"}
    }

    await hass.services.async_call(DOMAIN, "clear_override", target, blocking=True)
    await hass.async_block_till_done()
    assert local(hass, "sensor.room_wake_up") == "02 07:00"


async def test_override_past_bedtime(hass: HomeAssistant, freezer) -> None:
    """An override moves a bedtime already reached."""
    entry = await add_rhythm(hass)
    await go_to(hass, freezer, START.replace(hour=22, minute=40))
    assert hass.states.get("binary_sensor.home_night").state == "on"
    await hass.services.async_call(
        DOMAIN,
        "set_override",
        {"config_entry_id": entry.entry_id, "date": "2026-06-01", "bed": "23:30"},
        blocking=True,
    )
    assert hass.states.get("binary_sensor.home_night").state == "off"


async def test_parent_changes(hass: HomeAssistant) -> None:
    """A child follows its parent, and its removal is reported."""
    parent = await add_rhythm(hass)
    child = await add_rhythm(hass, "Room", parent=parent.entry_id)
    hass.config_entries.async_update_entry(
        parent, data={"wake_default": "08:00:00", "bed_default": "22:30:00"}
    )
    await hass.async_block_till_done()
    assert local(hass, "sensor.room_wake_up") == "02 08:00"

    await hass.config_entries.async_remove(parent.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.room_wake_up").state == "unknown"
    assert hass.states.get("binary_sensor.room_night").state == "unknown"
    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, f"missing_parent_{child.entry_id}")


async def test_missing_entity(hass: HomeAssistant) -> None:
    """A rule that reads a deleted entity is reported."""
    entry = await add_rhythm(
        hass,
        rules=[rule("Gone", wake={"time_entities": ["sensor.gone"], "offset": 0})],
    )
    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, f"missing_entities_{entry.entry_id}"
    )
    assert issue.translation_placeholders["entities"] == "sensor.gone"
    assert hass.states.get("sensor.home_wake_up").attributes["skipped_rules"] == [
        {"rule": "Gone", "problem": "time_unavailable"}
    ]


async def test_unknown_rhythm(hass: HomeAssistant) -> None:
    """Actions refuse a rhythm that does not exist."""
    await add_rhythm(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "get_schedule",
            {"config_entry_id": "nope"},
            blocking=True,
            return_response=True,
        )


async def test_diagnostics_and_unload(hass: HomeAssistant, freezer) -> None:
    """Diagnostics describe the week, and unloading stops the updates."""
    entry = await add_rhythm(hass)
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert len(result["schedule"]) == 7
    assert await hass.config_entries.async_unload(entry.entry_id)
    await go_to(hass, freezer, START + timedelta(days=1))
    assert hass.states.get("sensor.home_wake_up").state == "unavailable"
