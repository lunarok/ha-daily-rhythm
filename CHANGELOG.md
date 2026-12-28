# Changelog

Chaque version est décrite en français, puis en anglais. / Each version is described in French, then in English.

## [0.2.0] - 2026-12-28

### Français

Une heure peut désormais combiner plusieurs sources (la plus tôt ou la plus tardive) et être bornée (pas avant, pas après). `get_schedule` indique la source retenue et la borne appliquée.

- Avec la plus tôt ou la plus tardive, l'heure fixe se compare aux entités, et le décalage s'applique à elle aussi.
- Les capteurs indiquent la source et la borne. `get_schedule` et les diagnostics donnent aussi l'heure de chaque source.
- Les règles existantes ne changent pas.

### English

A time can now combine several sources (earliest or latest) and be limited (not before, not after). `get_schedule` reports the chosen source and any limit applied.

- With the earliest or the latest, the fixed time is compared with the entities, and the shift applies to it too.
- The sensors report the source and the limit. `get_schedule` and the diagnostics also give the time of each source.
- Existing rules do not change.

## [0.1.0] - 2026-12-28

### Français

Première version.

- Rythmes par foyer, pièce ou personne, avec héritage d'un rythme parent.
- Règles ordonnées pour le lever, le coucher ou les deux. Conditions : jours de la semaine, jour ouvré, calendrier, dates, état ou attribut d'une entité.
- Heure fixe, ou heure lue sur des entités (calendrier, capteur, `input_datetime`, `time`, `datetime`) avec un décalage en minutes.
- Coucher selon le lendemain, et coucher après minuit.
- Capteurs de lever, de coucher et de règle en vigueur, et capteur binaire de nuit.
- Actions `get_schedule`, `set_override` et `clear_override`.
- Réparations quand une entité ou un rythme parent n'existe plus, et diagnostics.
- Interface et documentation en français et en anglais.

### English

First version.

- Rhythms by household, room or person, inheriting from a parent rhythm.
- Ordered rules for the wake-up time, the bedtime or both. Conditions: days of the week, workday, calendar, dates, state or attribute of an entity.
- A fixed time, or a time read from entities (calendar, sensor, `input_datetime`, `time`, `datetime`) with a shift in minutes.
- Bedtime depending on the next day, and bedtime past midnight.
- Wake-up, bedtime and rule sensors, and a night binary sensor.
- Actions `get_schedule`, `set_override` and `clear_override`.
- Repairs when an entity or a parent rhythm no longer exists, and diagnostics.
- Interface and documentation in French and in English.
