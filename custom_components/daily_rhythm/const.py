"""Constants for Daily Rhythm."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "daily_rhythm"

SUBENTRY_RULE: Final = "rule"

CONF_PARENT: Final = "parent"
CONF_WAKE_DEFAULT: Final = "wake_default"
CONF_BED_DEFAULT: Final = "bed_default"

CONF_ORDER: Final = "order"
CONF_APPLIES_TO: Final = "applies_to"
CONF_MATCH: Final = "match"
CONF_WEEKDAYS: Final = "weekdays"
CONF_WORKDAY_ENTITY: Final = "workday_entity"
CONF_WORKDAY_IS: Final = "workday_is"
CONF_CALENDAR_ENTITY: Final = "calendar_entity"
CONF_CALENDAR_IS: Final = "calendar_is"
CONF_CALENDAR_TITLE: Final = "calendar_title"
CONF_DATE_FROM: Final = "date_from"
CONF_DATE_TO: Final = "date_to"
CONF_STATE_ENTITY: Final = "state_entity"
CONF_STATE_VALUE: Final = "state_value"
CONF_STATE_ATTRIBUTE: Final = "state_attribute"
CONF_STATE_ATTRIBUTE_TOMORROW: Final = "state_attribute_tomorrow"

CONF_WAKE: Final = "wake"
CONF_BED: Final = "bed"
CONF_EVALUATED_DAY: Final = "evaluated_day"
CONF_TIME: Final = "time"
CONF_TIME_ENTITIES: Final = "time_entities"
CONF_OFFSET: Final = "offset"
CONF_EVENT_TITLE: Final = "event_title"
CONF_ANY_DAY: Final = "any_day"
CONF_COMBINE: Final = "combine"
# Section of the form. The rule keeps its two fields next to the others.
CONF_BOUNDS: Final = "bounds"
CONF_NOT_BEFORE: Final = "not_before"
CONF_NOT_AFTER: Final = "not_after"

APPLIES_BOTH: Final = "both"
MATCH_ALL: Final = "all"
MATCH_ANY: Final = "any"
WORKDAY_ON: Final = "workday"
WORKDAY_OFF: Final = "day_off"
CALENDAR_EVENT: Final = "event"
CALENDAR_NO_EVENT: Final = "no_event"
SAME_DAY: Final = "same_day"
NEXT_DAY: Final = "next_day"

WEEKDAYS: Final = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

SERVICE_GET_SCHEDULE: Final = "get_schedule"
SERVICE_SET_OVERRIDE: Final = "set_override"
SERVICE_CLEAR_OVERRIDE: Final = "clear_override"

UPDATE_INTERVAL: Final = timedelta(minutes=15)
# How long a sensor keeps showing a time that has just been reached. Time
# triggers that follow the sensor must fire before it moves to the next day.
ROLL_GRACE: Final = timedelta(seconds=5)
# Days looked at to find the next wake-up and the next bedtime.
LOOKAHEAD_DAYS: Final = 8
MAX_SCHEDULE_DAYS: Final = 31
