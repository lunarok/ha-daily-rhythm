"""Tests of the rule engine."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.daily_rhythm.engine import (
    Bound,
    Combine,
    Conditions,
    EntityValue,
    Event,
    Kind,
    Problem,
    Reason,
    Rhythm,
    Rule,
    Snapshot,
    TimeSpec,
    resolve,
)

TZ = ZoneInfo("Europe/Paris")
MONDAY = date(2026, 6, 1)
TUESDAY = date(2026, 6, 2)
SATURDAY = date(2026, 6, 6)
DEFAULTS = {Kind.WAKE: time(7), Kind.BED: time(22, 30)}
WORKDAY = "binary_sensor.workday"
HOLIDAYS = "calendar.holidays"
LESSONS = "calendar.lessons"


def at(day: date, hour: int, minute: int = 0) -> datetime:
    """Return a local moment."""
    return datetime.combine(day, time(hour, minute), TZ)


def snap(**kwargs) -> Snapshot:
    """Return a snapshot taken on Monday at 10:00."""
    return Snapshot(at(MONDAY, 10), TZ, **kwargs)


def rule(name="rule", order=10, wake=None, bed=None, next_day=False, **conditions):
    """Return a rule."""
    times = {}
    if wake is not None:
        times[Kind.WAKE] = wake if isinstance(wake, TimeSpec) else TimeSpec(wake)
    if bed is not None:
        times[Kind.BED] = bed if isinstance(bed, TimeSpec) else TimeSpec(bed)
    return Rule(name, order, Conditions(**conditions), times, next_day)


def rhythm(*rules, **kwargs) -> Rhythm:
    """Return a rhythm with default times."""
    return Rhythm("Home", kwargs.pop("defaults", DEFAULTS), rules, **kwargs)


def entity_time(*entities, **kwargs) -> TimeSpec:
    """Return a variable time."""
    minutes = kwargs.pop("minutes", 0)
    return TimeSpec(entities=entities, offset=timedelta(minutes=minutes), **kwargs)


def test_default() -> None:
    """Without a rule, the default applies."""
    found = resolve(rhythm(), Kind.WAKE, MONDAY, snap())
    assert found.moment == at(MONDAY, 7)
    assert found.reason is Reason.DEFAULT
    assert found.rhythm == "Home"


def test_first_matching_rule_wins() -> None:
    """Rules are read by order, not by position."""
    home = rhythm(
        rule("second", 20, wake=time(9)),
        rule("first", 10, wake=time(8)),
        rule("other day", 5, wake=time(6), weekdays=frozenset({5})),
    )
    assert resolve(home, Kind.WAKE, MONDAY, snap()).rule == "first"
    assert resolve(home, Kind.WAKE, SATURDAY, snap()).rule == "other day"


def test_rule_only_gives_its_kind() -> None:
    """A wake-up rule does not touch the bedtime."""
    found = resolve(rhythm(rule(wake=time(9))), Kind.BED, MONDAY, snap())
    assert found.moment == at(MONDAY, 22, 30)


@pytest.mark.parametrize(
    ("match_any", "day", "applies"),
    [
        (False, SATURDAY, False),
        (False, MONDAY, True),
        (True, SATURDAY, True),
        (True, TUESDAY, False),
    ],
)
def test_all_and_any(match_any: bool, day: date, applies: bool) -> None:
    """Conditions combine with all or any."""
    weekdays = {0, 5} if match_any else {0}
    home = rhythm(
        rule(
            wake=time(9),
            match_any=match_any,
            weekdays=frozenset(weekdays),
            workday_entity=WORKDAY,
        )
    )
    workdays = {MONDAY: True, TUESDAY: False, SATURDAY: False}
    found = resolve(home, Kind.WAKE, day, snap(workdays={WORKDAY: workdays}))
    assert (found.reason is Reason.RULE) is applies


def test_dates_are_inclusive() -> None:
    """Both ends of a date range count."""
    home = rhythm(rule(wake=time(9), date_from=MONDAY, date_to=TUESDAY))
    days = [MONDAY - timedelta(days=1) + timedelta(days=i) for i in range(4)]
    reasons = [resolve(home, Kind.WAKE, day, snap()).reason for day in days]
    assert reasons == [Reason.DEFAULT, Reason.RULE, Reason.RULE, Reason.DEFAULT]


def test_calendar_condition() -> None:
    """All-day events cover their days, their end excluded."""
    holidays = Event(at(MONDAY, 0), at(TUESDAY, 0), "Summer holidays", True)
    data = snap(calendars={HOLIDAYS: [holidays]})
    during = rhythm(rule(wake=time(9), calendar_entity=HOLIDAYS))
    assert resolve(during, Kind.WAKE, MONDAY, data).reason is Reason.RULE
    assert resolve(during, Kind.WAKE, TUESDAY, data).reason is Reason.DEFAULT

    outside = rhythm(rule(wake=time(9), calendar_entity=HOLIDAYS, calendar_event=False))
    assert resolve(outside, Kind.WAKE, MONDAY, data).reason is Reason.DEFAULT
    assert resolve(outside, Kind.WAKE, TUESDAY, data).reason is Reason.RULE

    titled = rhythm(
        rule(wake=time(9), calendar_entity=HOLIDAYS, calendar_title="HOLIDAY")
    )
    assert resolve(titled, Kind.WAKE, MONDAY, data).reason is Reason.RULE
    other = rhythm(rule(wake=time(9), calendar_entity=HOLIDAYS, calendar_title="trip"))
    assert resolve(other, Kind.WAKE, MONDAY, data).reason is Reason.DEFAULT


def test_unavailable_condition_is_reported() -> None:
    """An unreadable condition skips the rule and says so."""
    home = rhythm(rule(wake=time(9), calendar_entity=HOLIDAYS, calendar_event=False))
    found = resolve(home, Kind.WAKE, MONDAY, snap())
    assert found.reason is Reason.DEFAULT
    assert found.skipped[0].problem is Problem.CONDITION_UNAVAILABLE
    assert not found.reliable


def test_bedtime_looks_at_next_day() -> None:
    """A bedtime can depend on whether tomorrow is a school day."""
    home = rhythm(
        rule(bed=time(21), next_day=True, workday_entity=WORKDAY),
    )
    data = snap(workdays={WORKDAY: {MONDAY: False, TUESDAY: True}})
    sunday = MONDAY - timedelta(days=1)
    assert resolve(home, Kind.BED, MONDAY, data).moment == at(MONDAY, 21)
    assert resolve(home, Kind.BED, sunday, data).reason is Reason.DEFAULT


def test_bedtime_past_midnight() -> None:
    """A bedtime before noon belongs to the following night."""
    home = rhythm(defaults={Kind.WAKE: time(7), Kind.BED: time(0, 30)})
    assert resolve(home, Kind.BED, MONDAY, snap()).moment == at(TUESDAY, 0, 30)


def test_inheritance() -> None:
    """A child completes its parent, and its own default hides the parent."""
    parent = rhythm(
        rule("late", wake=time(9), bed=time(23), weekdays=frozenset({5})),
        overrides={TUESDAY: {Kind.WAKE: time(5)}},
    )
    child = Rhythm("Room", {Kind.BED: time(20)}, parent=parent)
    assert resolve(child, Kind.WAKE, MONDAY, snap()).moment == at(MONDAY, 7)
    late = resolve(child, Kind.WAKE, SATURDAY, snap())
    assert (late.rule, late.rhythm) == ("late", "Home")
    assert resolve(child, Kind.BED, SATURDAY, snap()).moment == at(SATURDAY, 20)
    assert resolve(child, Kind.WAKE, TUESDAY, snap()).reason is Reason.OVERRIDE


def test_override_first() -> None:
    """An override goes over the rules, for its day only."""
    home = rhythm(rule(wake=time(9)), overrides={MONDAY: {Kind.WAKE: time(5, 45)}})
    assert resolve(home, Kind.WAKE, MONDAY, snap()).moment == at(MONDAY, 5, 45)
    assert resolve(home, Kind.WAKE, TUESDAY, snap()).moment == at(TUESDAY, 9)


def test_first_event_of_the_day() -> None:
    """The wake-up can follow the first lesson."""
    lessons = [
        Event(at(TUESDAY, 10), at(TUESDAY, 11), "Physics"),
        Event(at(TUESDAY, 8, 30), at(TUESDAY, 10), "History"),
        Event(at(TUESDAY, 0), at(SATURDAY, 0), "Exam week", True),
    ]
    data = snap(calendars={LESSONS: lessons})
    home = rhythm(rule(wake=entity_time(LESSONS, minutes=-60)))
    assert resolve(home, Kind.WAKE, TUESDAY, data).moment == at(TUESDAY, 7, 30)

    empty = resolve(home, Kind.WAKE, MONDAY, data)
    assert empty.moment == at(MONDAY, 7)
    assert empty.skipped[0].problem is Problem.NO_TIME
    assert empty.reliable

    physics = rhythm(rule(wake=entity_time(LESSONS, event_title="physics")))
    assert resolve(physics, Kind.WAKE, TUESDAY, data).moment == at(TUESDAY, 10)

    sleep = rhythm(rule(bed=entity_time(LESSONS, minutes=-600), next_day=True))
    assert resolve(sleep, Kind.BED, MONDAY, data).moment == at(MONDAY, 22, 30)


def test_dawn_on_fasting_days() -> None:
    """Today's and tomorrow's sensors complete each other."""
    dawn = "sensor.dawn"
    dawn_tomorrow = "sensor.dawn_tomorrow"
    fasting = "binary_sensor.fasting"
    home = rhythm(
        rule(
            "fast",
            wake=entity_time(dawn, dawn_tomorrow, minutes=-30),
            state_entity=fasting,
            state_value="on",
            state_attribute_tomorrow="fasting_tomorrow",
        )
    )
    entities = {
        dawn: EntityValue(at(MONDAY, 4, 10).astimezone(UTC).isoformat()),
        dawn_tomorrow: EntityValue(at(TUESDAY, 4, 9).astimezone(UTC).isoformat()),
        fasting: EntityValue("off", {"fasting_tomorrow": True}),
    }
    data = snap(entities=entities)
    assert resolve(home, Kind.WAKE, MONDAY, data).reason is Reason.DEFAULT
    assert resolve(home, Kind.WAKE, TUESDAY, data).moment == at(TUESDAY, 3, 39)
    # Nothing is known after tomorrow.
    assert resolve(home, Kind.WAKE, SATURDAY, data).reason is Reason.DEFAULT


def test_state_is_only_known_today() -> None:
    """A state says nothing about the following days."""
    home = rhythm(rule(wake=time(9), state_entity="input_boolean.x", state_value="on"))
    data = snap(entities={"input_boolean.x": EntityValue("on")})
    assert resolve(home, Kind.WAKE, MONDAY, data).reason is Reason.RULE
    later = resolve(home, Kind.WAKE, TUESDAY, data)
    assert later.reason is Reason.DEFAULT
    assert not later.skipped


@pytest.mark.parametrize("value", ["06:20:00", "6:20"])
def test_time_of_day_entity(value: str) -> None:
    """A time without a date is valid every day."""
    home = rhythm(rule(wake=entity_time("time.alarm", minutes=10)))
    data = snap(entities={"time.alarm": EntityValue(value)})
    assert resolve(home, Kind.WAKE, SATURDAY, data).moment == at(SATURDAY, 6, 30)


@pytest.mark.parametrize("value", ["28", "on", "25:00", "2026-13-01 10:00:00"])
def test_not_a_time(value: str) -> None:
    """Other states are not read as times."""
    home = rhythm(rule(wake=entity_time("sensor.x")))
    data = snap(entities={"sensor.x": EntityValue(value)})
    assert resolve(home, Kind.WAKE, MONDAY, data).reason is Reason.DEFAULT


def test_time_from_another_day() -> None:
    """A moment is for its own day, unless told otherwise."""
    data = snap(entities={"sensor.x": EntityValue("2026-06-01 06:15:00")})
    strict = rhythm(rule(wake=entity_time("sensor.x")))
    assert resolve(strict, Kind.WAKE, MONDAY, data).moment == at(MONDAY, 6, 15)
    assert resolve(strict, Kind.WAKE, TUESDAY, data).reason is Reason.DEFAULT
    loose = rhythm(rule(wake=entity_time("sensor.x", any_day=True)))
    assert resolve(loose, Kind.WAKE, TUESDAY, data).moment == at(TUESDAY, 6, 15)


def test_reached_moment_is_kept() -> None:
    """A sensor that already shows the next moment does not lose today's."""
    data = snap(
        entities={"sensor.next": EntityValue("2026-06-02 06:00:00")},
        reached={"sensor.next": {MONDAY: at(MONDAY, 6)}},
    )
    home = rhythm(rule(wake=entity_time("sensor.next", minutes=30)))
    assert resolve(home, Kind.WAKE, MONDAY, data).moment == at(MONDAY, 6, 30)


def test_evening_moment_past_midnight() -> None:
    """A moment just after midnight is about the evening before."""
    data = snap(entities={"sensor.x": EntityValue("2026-06-02 00:20:00")})
    home = rhythm(rule(bed=entity_time("sensor.x")))
    assert resolve(home, Kind.BED, MONDAY, data).moment == at(TUESDAY, 0, 20)


DAWN = "sensor.dawn"
SUNSET = "sensor.sunset"


@pytest.mark.parametrize(
    ("combine", "source", "moment"),
    [
        (Combine.EARLIEST, DAWN, at(MONDAY, 5, 30)),
        (Combine.LATEST, "time.alarm", at(MONDAY, 7, 30)),
    ],
)
def test_earliest_and_latest(combine: Combine, source: str, moment: datetime) -> None:
    """All sources compare, the unavailable ones left out."""
    data = snap(
        entities={
            "time.alarm": EntityValue("08:00:00"),
            DAWN: EntityValue("2026-06-01 06:00:00"),
        }
    )
    spec = entity_time(
        "sensor.gone", "time.alarm", DAWN, fixed=time(7), combine=combine, minutes=-30
    )
    found = resolve(rhythm(rule(wake=spec)), Kind.WAKE, MONDAY, data)
    assert (found.source, found.moment) == (source, moment)
    # The shift applies to each source, the fixed time included.
    assert {item.source: item.moment for item in found.candidates} == {
        "time": at(MONDAY, 6, 30),
        "sensor.gone": None,
        "time.alarm": at(MONDAY, 7, 30),
        DAWN: at(MONDAY, 5, 30),
    }
    # The missing source could change the answer.
    assert not found.reliable


def test_combined_without_any_source() -> None:
    """Without a time to compare, the rule is skipped, limits or not."""
    spec = entity_time(DAWN, combine=Combine.LATEST, not_before=time(6))
    found = resolve(rhythm(rule(wake=spec)), Kind.WAKE, MONDAY, snap())
    assert found.reason is Reason.DEFAULT
    assert found.source is None
    assert found.skipped[0].problem is Problem.TIME_UNAVAILABLE


def test_first_keeps_the_fixed_time() -> None:
    """A fixed time goes first and is not shifted, unless sources are compared."""
    data = snap(entities={"time.alarm": EntityValue("05:00:00")})
    spec = entity_time("time.alarm", fixed=time(7), minutes=-60)
    found = resolve(rhythm(rule(wake=spec)), Kind.WAKE, MONDAY, data)
    assert (found.source, found.moment) == ("time", at(MONDAY, 7))


def test_first_prefers_the_day_itself() -> None:
    """A time borrowed from another day comes after a time for the day."""
    data = snap(
        entities={
            DAWN: EntityValue("2026-06-01 05:00:00"),
            "sensor.tomorrow": EntityValue("2026-06-02 04:59:00"),
        }
    )
    home = rhythm(rule(wake=entity_time(DAWN, "sensor.tomorrow", any_day=True)))
    found = resolve(home, Kind.WAKE, TUESDAY, data)
    assert (found.source, found.moment) == ("sensor.tomorrow", at(TUESDAY, 4, 59))
    assert resolve(home, Kind.WAKE, SATURDAY, data).source == DAWN


@pytest.mark.parametrize(
    ("combine", "moment"),
    [(Combine.EARLIEST, at(MONDAY, 23)), (Combine.LATEST, at(TUESDAY, 0, 30))],
)
def test_compare_bedtimes_around_midnight(combine: Combine, moment: datetime) -> None:
    """Half past midnight is later than eleven in the evening."""
    data = snap(entities={"sensor.x": EntityValue("2026-06-02 00:30:00")})
    spec = entity_time("sensor.x", fixed=time(23), combine=combine)
    found = resolve(rhythm(rule(bed=spec)), Kind.BED, MONDAY, data)
    assert found.moment == moment


@pytest.mark.parametrize(
    ("value", "limits", "expected", "bounded"),
    [
        ("04:30", {"not_before": time(6)}, (6, 0), Bound.NOT_BEFORE),
        ("06:30", {"not_before": time(6)}, (6, 30), None),
        ("09:40", {"not_after": time(9)}, (9, 0), Bound.NOT_AFTER),
        ("04:30", {"not_before": time(6), "not_after": time(9)}, (6, 0), "not_before"),
        ("09:40", {"not_before": time(6), "not_after": time(9)}, (9, 0), "not_after"),
        ("09:00", {"not_before": time(6), "not_after": time(9)}, (9, 0), None),
    ],
)
def test_limits(value, limits, expected, bounded) -> None:
    """Limits correct the result and say so."""
    data = snap(entities={"time.x": EntityValue(value)})
    home = rhythm(rule(wake=entity_time("time.x", **limits)))
    found = resolve(home, Kind.WAKE, MONDAY, data)
    assert found.moment == at(MONDAY, *expected)
    assert found.bounded == bounded


def test_limits_apply_after_the_shift() -> None:
    """A limit is not shifted, even when the shift leaves the day."""
    data = snap(entities={"time.x": EntityValue("00:30")})
    home = rhythm(rule(wake=entity_time("time.x", minutes=-60, not_before=time(6))))
    assert resolve(home, Kind.WAKE, MONDAY, data).moment == at(MONDAY, 6)


@pytest.mark.parametrize(
    ("value", "moment", "bounded"),
    [
        ("21:00", at(MONDAY, 22), Bound.NOT_BEFORE),
        ("23:50", at(MONDAY, 23, 50), None),
        ("01:15", at(TUESDAY, 0, 30), Bound.NOT_AFTER),
    ],
)
def test_bedtime_limits(value: str, moment: datetime, bounded: Bound | None) -> None:
    """A bedtime limit before noon is past midnight."""
    data = snap(entities={"time.x": EntityValue(value)})
    spec = entity_time("time.x", not_before=time(22), not_after=time(0, 30))
    found = resolve(rhythm(rule(bed=spec)), Kind.BED, MONDAY, data)
    assert (found.moment, found.bounded) == (moment, bounded)


def test_clock_changes() -> None:
    """Fixed times keep their local hour, shifts are real durations."""
    spring = date(2026, 3, 29)
    autumn = date(2026, 10, 25)
    for day in (spring, autumn):
        assert resolve(rhythm(), Kind.WAKE, day, snap()).moment == at(day, 7)
    # 02:30 does not exist on that night.
    early = rhythm(defaults={Kind.WAKE: time(2, 30)})
    assert resolve(early, Kind.WAKE, spring, snap()).moment.hour == 3
    data = snap(entities={"time.x": EntityValue("07:00:00")})
    shifted = rhythm(rule(wake=entity_time("time.x", minutes=-360)))
    found = resolve(shifted, Kind.WAKE, spring, data).moment
    assert (found.hour, found.minute) == (0, 0)


def test_nothing_known() -> None:
    """Without a default nor a parent, there is no time."""
    found = resolve(Rhythm("Lost"), Kind.WAKE, MONDAY, snap())
    assert found.moment is None
    assert found.reason is None
