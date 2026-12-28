"""Tests of the configuration."""

import json
from pathlib import Path

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.daily_rhythm.const import DOMAIN
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

DEFAULTS = {"wake_default": "07:00:00", "bed_default": "22:30:00"}
CONDITIONS = {"match": "all", "workday_is": "workday", "calendar_is": "event"}


async def add_home(hass: HomeAssistant) -> MockConfigEntry:
    """Set up a rhythm."""
    entry = MockConfigEntry(domain=DOMAIN, title="Home", data=DEFAULTS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_create(hass: HomeAssistant) -> None:
    """A rhythm without a parent needs both times."""
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert "parent" not in result["data_schema"].schema
    result = await flow.async_configure(result["flow_id"], {"name": "Home"})
    assert result["step_id"] == "defaults"
    result = await flow.async_configure(result["flow_id"], {"wake_default": "07:00:00"})
    assert result["errors"] == {"bed_default": "default_required"}
    result = await flow.async_configure(result["flow_id"], DEFAULTS)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Home"
    assert result["data"] == DEFAULTS


async def test_child_and_reconfigure(hass: HomeAssistant) -> None:
    """A child may leave its times empty, and cannot become its own ancestor."""
    home = await add_home(hass)
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await flow.async_configure(
        result["flow_id"], {"name": "Room", "parent": home.entry_id}
    )
    result = await flow.async_configure(result["flow_id"], {})
    assert result["data"] == {"parent": home.entry_id}
    await hass.async_block_till_done()

    result = await flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": home.entry_id}
    )
    assert "parent" not in result["data_schema"].schema
    result = await flow.async_configure(result["flow_id"], {"name": "House"})
    result = await flow.async_configure(
        result["flow_id"], {**DEFAULTS, "wake_default": "06:00:00"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert home.title == "House"
    assert home.data["wake_default"] == "06:00:00"


async def test_rule(hass: HomeAssistant) -> None:
    """A rule is created, then changed."""
    home = await add_home(hass)
    flow = hass.config_entries.subentries
    result = await flow.async_init(
        (home.entry_id, "rule"), context={"source": SOURCE_USER}
    )
    result = await flow.async_configure(
        result["flow_id"], {"name": "Lessons", "order": 10, "applies_to": "both"}
    )
    assert result["step_id"] == "conditions"
    bad = {**CONDITIONS, "date_from": "2026-06-02", "date_to": "2026-06-01"}
    result = await flow.async_configure(
        result["flow_id"], {**bad, "state_entity": "sensor.x"}
    )
    assert result["errors"] == {
        "date_to": "dates_reversed",
        "state_value": "state_required",
    }
    result = await flow.async_configure(
        result["flow_id"],
        {**CONDITIONS, "state_entity": "sensor.x", "state_value": "on"},
    )
    assert result["step_id"] == "wake"
    result = await flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "one_time_source"}
    result = await flow.async_configure(
        result["flow_id"], {"time_entities": ["calendar.lessons"], "offset": -60}
    )
    assert result["step_id"] == "bed"
    result = await flow.async_configure(
        result["flow_id"], {"time": "21:00:00", "evaluated_day": "next_day"}
    )
    assert result["errors"] == {"evaluated_day": "state_next_day"}
    result = await flow.async_configure(
        result["flow_id"], {"time": "21:00:00", "evaluated_day": "same_day"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    (rule,) = home.subentries.values()
    assert rule.data == {
        "order": 10,
        "match": "all",
        "state_entity": "sensor.x",
        "state_value": "on",
        "wake": {
            "time_entities": ["calendar.lessons"],
            "offset": -60,
            "any_day": False,
        },
        "bed": {"time": "21:00:00", "evaluated_day": "same_day"},
    }

    result = await flow.async_init(
        (home.entry_id, "rule"),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": rule.subentry_id},
    )
    result = await flow.async_configure(
        result["flow_id"], {"name": "Saturday", "order": 5, "applies_to": "wake"}
    )
    result = await flow.async_configure(
        result["flow_id"], {**CONDITIONS, "weekdays": ["sat"]}
    )
    result = await flow.async_configure(result["flow_id"], {"time": "09:00:00"})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    (rule,) = home.subentries.values()
    assert rule.title == "Saturday"
    assert rule.data == {
        "order": 5,
        "match": "all",
        "weekdays": ["sat"],
        "wake": {"time": "09:00:00"},
    }


async def test_combined_and_limited(hass: HomeAssistant) -> None:
    """Sources can be compared and limited, and the limits come back."""
    home = await add_home(hass)
    flow = hass.config_entries.subentries
    result = await flow.async_init(
        (home.entry_id, "rule"), context={"source": SOURCE_USER}
    )
    flow_id = result["flow_id"]
    await flow.async_configure(
        flow_id, {"name": "Dawn", "order": 10, "applies_to": "both"}
    )
    result = await flow.async_configure(flow_id, CONDITIONS)
    assert result["data_schema"].schema["bounds"].options["collapsed"]

    both = {"time": "07:00:00", "time_entities": ["sensor.dawn"], "offset": -10}
    result = await flow.async_configure(flow_id, both)
    assert result["errors"] == {"base": "one_time_source"}
    both["combine"] = "earliest"
    limits = {"not_before": "09:00:00", "not_after": "06:00:00"}
    result = await flow.async_configure(flow_id, {**both, "bounds": limits})
    assert result["errors"] == {"base": "bounds_reversed"}
    limits = {"not_before": "06:00:00", "not_after": "09:00:00"}
    result = await flow.async_configure(flow_id, {**both, "bounds": limits})
    assert result["step_id"] == "bed"

    bed = {"time": "22:00:00", "evaluated_day": "same_day"}
    limits = {"not_before": "00:30:00", "not_after": "21:00:00"}
    result = await flow.async_configure(flow_id, {**bed, "bounds": limits})
    assert result["errors"] == {"base": "bounds_reversed"}
    limits = {"not_before": "21:00:00", "not_after": "00:30:00"}
    result = await flow.async_configure(flow_id, {**bed, "bounds": limits})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    (rule,) = home.subentries.values()
    assert rule.data["wake"] == {
        "time": "07:00:00",
        "time_entities": ["sensor.dawn"],
        "combine": "earliest",
        "offset": -10,
        "any_day": False,
        "not_before": "06:00:00",
        "not_after": "09:00:00",
    }
    assert rule.data["bed"] == {**bed, **limits}

    result = await flow.async_init(
        (home.entry_id, "rule"),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": rule.subentry_id},
    )
    flow_id = result["flow_id"]
    await flow.async_configure(
        flow_id, {"name": "Dawn", "order": 10, "applies_to": "wake"}
    )
    result = await flow.async_configure(flow_id, CONDITIONS)
    bounds = result["data_schema"].schema["bounds"]
    assert not bounds.options["collapsed"]
    assert {
        str(key): key.description["suggested_value"] for key in bounds.schema.schema
    } == {"not_before": "06:00:00", "not_after": "09:00:00"}
    # Emptied limits go away.
    result = await flow.async_configure(flow_id, {"time": "08:00:00", "bounds": {}})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    (rule,) = home.subentries.values()
    assert rule.data["wake"] == {"time": "08:00:00"}


def _keys(value, prefix=""):
    if isinstance(value, dict):
        return {
            k for key, item in value.items() for k in _keys(item, f"{prefix}/{key}")
        }
    return {prefix}


def test_translations_match() -> None:
    """French and English have the same keys."""
    folder = Path(__file__).parent.parent / "custom_components" / DOMAIN
    texts = [
        json.loads((folder / "translations" / f"{language}.json").read_text("utf-8"))
        for language in ("en", "fr")
    ]
    assert _keys(texts[0]) == _keys(texts[1])
