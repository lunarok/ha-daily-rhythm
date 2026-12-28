# Daily Rhythm

<img src="custom_components/daily_rhythm/brand/icon.png" alt="" width="96">

[Français](README.fr.md) · **English**

A Home Assistant integration that works out when each household, room or person gets up and goes to bed. Lights, blinds, alarm or heating then share the same times, instead of each automation having its own.

- **Ordered rules**: days of the week, workdays, calendars, dates, state of an entity.
- **Fixed or variable times**: 7:00, or "one hour before the first lesson", or "30 minutes before dawn".
- **Combine and limit times**: "dawn or 7:00, whichever is earlier, but never before 6:00" ([examples](docs/guide.en.md#combine-and-limit-times)).
- **Inheritance**: a room follows the household, except for what you set for it.
- **The next day matters**: go to bed earlier before a school day.
- **Overrides**: change a single day without touching the rules.

## Installation

Requires Home Assistant 2026.3 or later.

1. In HACS, open the menu, then **Custom repositories**. Add `https://github.com/lunarok/ha-daily-rhythm` with the type **Integration**.
2. Install **Daily Rhythm**, then restart Home Assistant.
3. In **Settings > Devices & services**, add **Daily Rhythm**.

## Entities

Each rhythm is a device with four entities.

| Entity | Content |
|---|---|
| Wake-up | Date and time of the next wake-up |
| Bedtime | Date and time of the next bedtime |
| Night | On between bedtime and wake-up |
| Rule in effect | Rule that gives the next change (diagnostic) |

The wake-up and bedtime sensors can be used directly as a time trigger:

```yaml
triggers:
  - trigger: time
    at: sensor.home_bedtime
```

Next: the [user guide](docs/guide.en.md), with examples, and the [changelog](CHANGELOG.md).

## License

[GPL-3.0](LICENSE)
