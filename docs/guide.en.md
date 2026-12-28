# User guide

[Français](guide.fr.md)

## How a time is chosen

For each day, and separately for the wake-up and the bedtime, the rhythm takes the first answer it finds:

1. the override set for that day;
2. the first rule that applies, in order;
3. the default time of the rhythm;
4. the answer of the parent rhythm, found in the same way.

The default time of a rhythm therefore goes before the rules of its parent. To follow the parent, leave it empty.

A bedtime before noon is past midnight: "00:30" for Friday means the night from Friday to Saturday.

## Rules

Add a rule from the integration page, with **Add a rule**.

### Conditions

| Condition | Met when |
|---|---|
| Days of the week | the day is in the list |
| Workday sensor | the day is a workday, or a day off |
| Calendar | an event is in progress that day, or none; the title can be filtered |
| Dates | the day is in the range, both ends included |
| Entity | the state, or an attribute, has the expected value |

The state of an entity is only known for today. A "guests" rule therefore changes tomorrow's wake-up only from midnight. If the entity has an attribute about tomorrow, enter it in **Attribute for tomorrow**.

A rule has at most one condition of each kind. For two calendars, create two rules.

### Variable time

Instead of a fixed time, choose one or more entities and a shift in minutes, negative for earlier.

- **Calendar**: start of the first event of the day, all-day events excluded.
- **Date and time** (sensor, `datetime`, `input_datetime`): used for the day it shows. To keep its time of day on other days, turn on **Accept a time from another day**.
- **Time only** (`time`, `input_datetime`, a sensor such as `06:30`): used every day.

With several entities, the first one that gives a time for the day is used. Their order only matters in this mode, **First available**.

If no entity gives a time for the day, the rule is skipped and the next one is read.

### Combine and limit times

**Combine times** tells how to choose when there are several sources:

| Choice | Resulting time |
|---|---|
| First available | the first entity that gives a time (default) |
| Earliest | the earliest of all sources |
| Latest | the latest of all sources |

With the earliest or the latest:

- the fixed time becomes a source like the others, filled in along with the entities;
- a source without a time for the day is left out;
- for a calendar, the first event of the day is always the one compared;
- for the bedtime, 00:30 is later than 23:00.

**The shift applies to each source before they are compared, the fixed time included.** With a shift of -60, a fixed time of 07:00 counts as 06:00. To compare with 07:00, enter 08:00, or use a limit instead, which is never shifted.

The **limits** then correct the result: with **Not before** 06:00, a time of 04:30 becomes 06:00. They work with all three choices, and do not create a time: without a source, the rule is skipped. For the bedtime, a limit before noon is past midnight.

| Need | Fixed time | Entities | Combine | Shift | Limits |
|---|---|---|---|---|---|
| Wake up at dawn or 7:00, whichever is earlier, but never before 6:00 | 07:00 | dawn sensor | Earliest | 0 | not before 06:00 |
| Bedtime at sunset or 22:00, whichever is later | 22:00 | sunset sensor | Latest | 0 | |
| Wake up one hour before the first event, between 6:30 and 9:00 | | calendar | First available | -60 | not before 06:30, not after 09:00 |

A dawn or sunset sensor often gives only the next date. Turn on **Accept a time from another day** for it to count on the following days too.

### Day to look at for the bedtime

With **Next day**, conditions and entities are read for the following day.

## Examples

### An adult, by working days

Default: wake-up at 7:00, bedtime at 22:30. Rule "Day off": the day is a day off, wake-up at 9:00.

### A child, by first lesson

A rhythm whose parent is the household, with these wake-up rules:

| Order | Rule | Conditions | Time |
|---|---|---|---|
| 10 | Holidays | an event is in progress in the holiday calendar | 9:00 |
| 20 | Lessons | none | timetable calendar, shift -60 |

On a day without lessons, the "Lessons" rule gives nothing and the default time applies.

### Bedtime before a school day

A bedtime rule, day to look at **Next day**, all conditions: the day is a workday, and no event is in progress in the holiday calendar. Time: 21:00.

### Fasting days

With an integration such as Muslim Calendar, which gives imsak for today and for tomorrow:

- entity condition: the Ramadan sensor, expected state `on`, attribute for today `fasting_today`, attribute for tomorrow `fasting_tomorrow`;
- wake-up time: the imsak sensors for today and for tomorrow, shift -30.

Put this rule first. For other fasting days, add a rule with the entity that tells them.

## Entities

The wake-up and bedtime sensors have these attributes:

| Attribute | Content |
|---|---|
| `time` | local time, for example `07:30` |
| `reason` | `override`, `rule` or `default` |
| `rule` | name of the rule |
| `rhythm` | rhythm that gave the time, itself or a parent |
| `source` | entity that gave the time of the rule, or `time` for the fixed time |
| `bounded` | `not_before` or `not_after` if a limit corrected the time, otherwise absent |
| `skipped_rules` | rules skipped, and why |

The "Rule in effect" sensor also has `source` and `bounded`.

Reasons: `condition_unavailable` (a condition cannot be read), `time_unavailable` (a time entity cannot be read), `no_time` (no time for that day).

A time that has been reached stays for five seconds, so that triggers work, then gives way to the next one. It no longer moves if its source changes, except with an override.

## Actions

Check the rules over two weeks, in **Developer tools > Actions**:

```yaml
action: daily_rhythm.get_schedule
data:
  config_entry_id: RHYTHM_ID
  days: 14
```

When a rule gives the time, the response also has `candidates`: the time of each source, after the shift and before the limits. It is empty for a source without a time that day.

Get up earlier on one day, then go back to the rules:

```yaml
action: daily_rhythm.set_override
data:
  config_entry_id: RHYTHM_ID
  date: "2027-03-12"
  wake: "05:30"
```

```yaml
action: daily_rhythm.clear_override
data:
  config_entry_id: RHYTHM_ID
  date: "2027-03-12"
```

The visual editor lists the rhythms and fills in the identifier.

## Automations

Turn off a bedroom at bedtime:

```yaml
triggers:
  - trigger: time
    at: sensor.bedroom_bedtime
actions:
  - action: light.turn_off
    target:
      area_id: bedroom
```

Allow lights during the day only:

```yaml
conditions:
  - condition: state
    entity_id: binary_sensor.bedroom_night
    state: "off"
```

Integrations that accept a date and time entity can read these sensors directly.
