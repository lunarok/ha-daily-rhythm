"""Configuration: rhythms, and their rules as subentries."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import time
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from .const import (
    APPLIES_BOTH,
    CALENDAR_EVENT,
    CALENDAR_NO_EVENT,
    CONF_ANY_DAY,
    CONF_APPLIES_TO,
    CONF_BED,
    CONF_BED_DEFAULT,
    CONF_BOUNDS,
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
    MATCH_ALL,
    MATCH_ANY,
    NEXT_DAY,
    SAME_DAY,
    SUBENTRY_RULE,
    WEEKDAYS,
    WORKDAY_OFF,
    WORKDAY_ON,
)
from .engine import NOON, Combine
from .model import entry_chain

SUGGESTED_DEFAULTS = {CONF_WAKE_DEFAULT: "07:00:00", CONF_BED_DEFAULT: "22:30:00"}
TIME_DOMAINS = ["calendar", "sensor", "input_datetime", "time", "datetime"]


def _choice(key: str, options: list[str], multiple: bool = False) -> Any:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=options, translation_key=key, multiple=multiple
        )
    )


class DailyRhythmConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create or change a rhythm."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._name = ""
        self._parent: str | None = None

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Rules are subentries."""
        return {SUBENTRY_RULE: RuleSubentryFlow}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Name the rhythm and choose its parent."""
        return await self._async_step_general("user", user_input, None)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change a rhythm."""
        return await self._async_step_general(
            "reconfigure", user_input, self._get_reconfigure_entry()
        )

    async def _async_step_general(
        self,
        step_id: str,
        user_input: dict[str, Any] | None,
        entry: ConfigEntry | None,
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._name = user_input[CONF_NAME]
            self._parent = user_input.get(CONF_PARENT)
            return await self.async_step_defaults()

        # A rhythm cannot inherit from itself or from its descendants.
        parents = [
            selector.SelectOptionDict(value=item.entry_id, label=item.title)
            for item in self._async_current_entries()
            if entry is None or entry not in entry_chain(self.hass, item)
        ]
        fields: dict[Any, Any] = {vol.Required(CONF_NAME): selector.TextSelector()}
        if parents:
            fields[vol.Optional(CONF_PARENT)] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=parents, mode=selector.SelectSelectorMode.DROPDOWN
                )
            )
        suggested: dict[str, Any] = {}
        if entry:
            suggested[CONF_NAME] = entry.title
            if any(item["value"] == entry.data.get(CONF_PARENT) for item in parents):
                suggested[CONF_PARENT] = entry.data[CONF_PARENT]
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(fields), suggested
            ),
        )

    async def async_step_defaults(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set the default times. They are optional when there is a parent."""
        reconfigure = self.source == "reconfigure"
        errors: dict[str, str] = {}
        if user_input is not None:
            if not self._parent:
                errors = {
                    key: "default_required"
                    for key in SUGGESTED_DEFAULTS
                    if not user_input.get(key)
                }
            if not errors:
                data = {key: value for key, value in user_input.items() if value}
                if self._parent:
                    data[CONF_PARENT] = self._parent
                if reconfigure:
                    return self.async_update_and_abort(
                        self._get_reconfigure_entry(), title=self._name, data=data
                    )
                return self.async_create_entry(title=self._name, data=data)

        suggested: Mapping[str, Any] = {} if self._parent else SUGGESTED_DEFAULTS
        if reconfigure:
            suggested = {**suggested, **self._get_reconfigure_entry().data}
        return self.async_show_form(
            step_id="defaults",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Optional(CONF_WAKE_DEFAULT): selector.TimeSelector(),
                        vol.Optional(CONF_BED_DEFAULT): selector.TimeSelector(),
                    }
                ),
                user_input if user_input is not None else suggested,
            ),
            errors=errors,
        )


GENERAL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_NAME): selector.TextSelector(),
        vol.Required(CONF_ORDER): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1, max=999, step=1, mode=selector.NumberSelectorMode.BOX
            )
        ),
        vol.Required(CONF_APPLIES_TO, default=CONF_WAKE): _choice(
            CONF_APPLIES_TO, [CONF_WAKE, CONF_BED, APPLIES_BOTH]
        ),
    }
)

CONDITIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_MATCH, default=MATCH_ALL): _choice(
            CONF_MATCH, [MATCH_ALL, MATCH_ANY]
        ),
        vol.Optional(CONF_WEEKDAYS): _choice(CONF_WEEKDAYS, WEEKDAYS, multiple=True),
        vol.Optional(CONF_WORKDAY_ENTITY): selector.EntitySelector(
            selector.EntitySelectorConfig(integration="workday", domain="binary_sensor")
        ),
        vol.Required(CONF_WORKDAY_IS, default=WORKDAY_ON): _choice(
            CONF_WORKDAY_IS, [WORKDAY_ON, WORKDAY_OFF]
        ),
        vol.Optional(CONF_CALENDAR_ENTITY): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="calendar")
        ),
        vol.Required(CONF_CALENDAR_IS, default=CALENDAR_EVENT): _choice(
            CONF_CALENDAR_IS, [CALENDAR_EVENT, CALENDAR_NO_EVENT]
        ),
        vol.Optional(CONF_CALENDAR_TITLE): selector.TextSelector(),
        vol.Optional(CONF_DATE_FROM): selector.DateSelector(),
        vol.Optional(CONF_DATE_TO): selector.DateSelector(),
        vol.Optional(CONF_STATE_ENTITY): selector.EntitySelector(),
        vol.Optional(CONF_STATE_VALUE): selector.TextSelector(),
        vol.Optional(CONF_STATE_ATTRIBUTE): selector.TextSelector(),
        vol.Optional(CONF_STATE_ATTRIBUTE_TOMORROW): selector.TextSelector(),
    }
)

TIME_FIELDS: dict[Any, Any] = {
    vol.Optional(CONF_TIME): selector.TimeSelector(),
    vol.Optional(CONF_TIME_ENTITIES): selector.EntitySelector(
        selector.EntitySelectorConfig(domain=TIME_DOMAINS, multiple=True)
    ),
    vol.Required(CONF_COMBINE, default=Combine.FIRST.value): _choice(
        CONF_COMBINE, [item.value for item in Combine]
    ),
    vol.Optional(CONF_OFFSET, default=0): selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=-1440,
            max=1440,
            step=1,
            unit_of_measurement="min",
            mode=selector.NumberSelectorMode.BOX,
        )
    ),
    vol.Optional(CONF_EVENT_TITLE): selector.TextSelector(),
    vol.Optional(CONF_ANY_DAY, default=False): selector.BooleanSelector(),
}
BOUNDS = (CONF_NOT_BEFORE, CONF_NOT_AFTER)
BOUNDS_SCHEMA = vol.Schema(
    {vol.Optional(key): selector.TimeSelector() for key in BOUNDS}
)
WAKE_SCHEMA = vol.Schema(TIME_FIELDS)
BED_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EVALUATED_DAY, default=SAME_DAY): _choice(
            CONF_EVALUATED_DAY, [SAME_DAY, NEXT_DAY]
        ),
        **TIME_FIELDS,
    }
)


class RuleSubentryFlow(ConfigSubentryFlow):
    """Create or change a rule."""

    def __init__(self) -> None:
        """Initialize the flow."""
        self._name = ""
        self._data: dict[str, Any] = {}
        self._applies: str = CONF_WAKE

    @property
    def _current(self) -> Mapping[str, Any]:
        """The rule being changed."""
        if self.source == "reconfigure":
            return self._get_reconfigure_subentry().data
        return {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a rule."""
        return await self._async_step_general("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a rule."""
        return await self._async_step_general("reconfigure", user_input)

    async def _async_step_general(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> SubentryFlowResult:
        if user_input is not None:
            self._name = user_input[CONF_NAME]
            self._applies = user_input[CONF_APPLIES_TO]
            self._data = {CONF_ORDER: int(user_input[CONF_ORDER])}
            return await self.async_step_conditions()

        if current := self._current:
            suggested = {
                CONF_NAME: self._get_reconfigure_subentry().title,
                CONF_ORDER: current[CONF_ORDER],
                CONF_APPLIES_TO: (
                    APPLIES_BOTH
                    if CONF_WAKE in current and CONF_BED in current
                    else CONF_BED
                    if CONF_BED in current
                    else CONF_WAKE
                ),
            }
        else:
            # Leave gaps, so that a rule can be inserted later.
            last = max(
                (
                    item.data[CONF_ORDER]
                    for item in self._get_entry().subentries.values()
                ),
                default=0,
            )
            suggested = {CONF_ORDER: min((last // 10 + 1) * 10, 999)}
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(GENERAL_SCHEMA, suggested),
        )

    async def async_step_conditions(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Set the conditions."""
        errors: dict[str, str] = {}
        if user_input is not None:
            first, last = user_input.get(CONF_DATE_FROM), user_input.get(CONF_DATE_TO)
            if first and last and first > last:
                errors[CONF_DATE_TO] = "dates_reversed"
            if user_input.get(CONF_STATE_ENTITY) and not user_input.get(
                CONF_STATE_VALUE
            ):
                errors[CONF_STATE_VALUE] = "state_required"
            if not errors:
                self._data |= _clean_conditions(user_input)
                if self._applies == CONF_BED:
                    return await self.async_step_bed()
                return await self.async_step_wake()
        return self.async_show_form(
            step_id="conditions",
            data_schema=self.add_suggested_values_to_schema(
                CONDITIONS_SCHEMA,
                user_input if user_input is not None else self._current,
            ),
            errors=errors,
        )

    async def async_step_wake(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Set the wake-up time."""
        errors: dict[str, str] = {}
        if user_input is not None and not (
            errors := _check_time(user_input, past_midnight=False)
        ):
            self._data[CONF_WAKE] = _clean_time(user_input)
            if self._applies == APPLIES_BOTH:
                return await self.async_step_bed()
            return self._finish()
        return self._show_time(CONF_WAKE, WAKE_SCHEMA, user_input, errors)

    async def async_step_bed(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Set the bedtime."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check_time(user_input, past_midnight=True)
            if (
                user_input[CONF_EVALUATED_DAY] == NEXT_DAY
                and self._data.get(CONF_STATE_ENTITY)
                and not self._data.get(CONF_STATE_ATTRIBUTE_TOMORROW)
            ):
                errors[CONF_EVALUATED_DAY] = "state_next_day"
            if not errors:
                self._data[CONF_BED] = _clean_time(user_input) | {
                    CONF_EVALUATED_DAY: user_input[CONF_EVALUATED_DAY]
                }
                return self._finish()
        return self._show_time(CONF_BED, BED_SCHEMA, user_input, errors)

    def _show_time(
        self,
        step_id: str,
        schema: vol.Schema,
        user_input: dict[str, Any] | None,
        errors: dict[str, str],
    ) -> SubentryFlowResult:
        if user_input is not None:
            suggested = user_input
        else:
            current = self._current.get(step_id, {})
            limits = {key: current[key] for key in BOUNDS if key in current}
            suggested = {**current, CONF_BOUNDS: limits}
        # The section is open when it holds something.
        collapsed = not any(suggested.get(CONF_BOUNDS, {}).values())
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                schema.extend(
                    {
                        vol.Optional(CONF_BOUNDS): section(
                            BOUNDS_SCHEMA, {"collapsed": collapsed}
                        )
                    }
                ),
                suggested,
            ),
            errors=errors,
        )

    def _finish(self) -> SubentryFlowResult:
        if self.source == "reconfigure":
            return self.async_update_and_abort(
                self._get_entry(),
                self._get_reconfigure_subentry(),
                title=self._name,
                data=self._data,
            )
        return self.async_create_entry(title=self._name, data=self._data)


def _clean_conditions(user_input: dict[str, Any]) -> dict[str, Any]:
    """Drop empty fields, and those of conditions that are not used."""
    data = {key: value for key, value in user_input.items() if value}
    for entity, details in (
        (CONF_WORKDAY_ENTITY, (CONF_WORKDAY_IS,)),
        (CONF_CALENDAR_ENTITY, (CONF_CALENDAR_IS, CONF_CALENDAR_TITLE)),
        (
            CONF_STATE_ENTITY,
            (CONF_STATE_VALUE, CONF_STATE_ATTRIBUTE, CONF_STATE_ATTRIBUTE_TOMORROW),
        ),
    ):
        if entity not in data:
            for key in details:
                data.pop(key, None)
    return data


def _check_time(user_input: dict[str, Any], *, past_midnight: bool) -> dict[str, str]:
    """Require a source, only one kind of it unless they are compared."""
    fixed, entities = user_input.get(CONF_TIME), user_input.get(CONF_TIME_ENTITIES)
    compared = user_input[CONF_COMBINE] != Combine.FIRST
    if not (fixed or entities) or (fixed and entities and not compared):
        return {"base": "one_time_source"}

    limits = user_input.get(CONF_BOUNDS, {})
    if all(limits.get(key) for key in BOUNDS):
        first, last = (time.fromisoformat(limits[key]) for key in BOUNDS)
        # A bedtime before noon comes after those of the evening.
        if (past_midnight and first < NOON, first) > (
            past_midnight and last < NOON,
            last,
        ):
            return {"base": "bounds_reversed"}
    return {}


def _clean_time(user_input: dict[str, Any]) -> dict[str, Any]:
    """Keep only what the chosen kind of time uses."""
    limits = user_input.get(CONF_BOUNDS, {})
    data: dict[str, Any] = {key: limits[key] for key in BOUNDS if limits.get(key)}
    if fixed := user_input.get(CONF_TIME):
        data[CONF_TIME] = fixed
    if (combine := user_input[CONF_COMBINE]) != Combine.FIRST:
        data[CONF_COMBINE] = combine
        data[CONF_OFFSET] = int(user_input.get(CONF_OFFSET, 0))
    if entities := user_input.get(CONF_TIME_ENTITIES):
        data[CONF_TIME_ENTITIES] = entities
        data[CONF_OFFSET] = int(user_input.get(CONF_OFFSET, 0))
        data[CONF_ANY_DAY] = user_input.get(CONF_ANY_DAY, False)
        if title := user_input.get(CONF_EVENT_TITLE):
            data[CONF_EVENT_TITLE] = title
    return data
