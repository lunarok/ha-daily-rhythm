# Guide d'utilisation

[English](guide.en.md)

## Comment une heure est choisie

Pour chaque jour, et séparément pour le lever et le coucher, le rythme prend la première réponse trouvée :

1. l'exception définie pour ce jour ;
2. la première règle qui s'applique, dans l'ordre ;
3. l'heure par défaut du rythme ;
4. la réponse du rythme parent, cherchée de la même façon.

L'heure par défaut d'un rythme passe donc avant les règles de son parent. Pour suivre le parent, laissez-la vide.

Un coucher avant midi est après minuit : « 0 h 30 » pour le vendredi désigne la nuit de vendredi à samedi.

## Règles

Ajoutez une règle depuis la page de l'intégration, avec **Ajouter une règle**.

### Conditions

| Condition | Remplie quand |
|---|---|
| Jours de la semaine | le jour est dans la liste |
| Capteur Jours ouvrés | le jour est ouvré, ou non ouvré |
| Calendrier | un événement est en cours ce jour-là, ou aucun ; le titre peut être filtré |
| Dates | le jour est dans la plage, bornes incluses |
| Entité | l'état, ou un attribut, a la valeur attendue |

L'état d'une entité n'est connu que pour aujourd'hui. Une règle « invités » ne change donc le lever de demain qu'à partir de minuit. Si l'entité a un attribut qui parle de demain, indiquez-le dans **Attribut pour demain**.

Une règle a au plus une condition de chaque sorte. Pour deux calendriers, créez deux règles.

### Heure variable

Au lieu d'une heure fixe, choisissez une ou plusieurs entités et un décalage en minutes, négatif pour avancer.

- **Calendrier** : début du premier événement du jour, hors événements sur la journée entière.
- **Date et heure** (capteur, `datetime`, `input_datetime`) : utilisée pour le jour qu'elle indique. Pour garder son heure les autres jours, activez **Accepter l'heure d'un autre jour**.
- **Heure seule** (`time`, `input_datetime`, capteur du type `06:30`) : utilisée tous les jours.

Si aucune entité ne donne d'heure pour le jour, la règle est ignorée et la suivante est lue.

### Jour regardé pour le coucher

Avec **Lendemain**, les conditions et les entités sont lues pour le jour suivant.

## Exemples

### Adulte, selon ses jours travaillés

Défaut : lever 7 h, coucher 22 h 30. Règle « Repos » : le jour n'est pas ouvré, lever 9 h.

### Enfant, selon son premier cours

Rythme avec le foyer pour parent, et ces règles pour le lever :

| Ordre | Règle | Conditions | Heure |
|---|---|---|---|
| 10 | Vacances | un événement est en cours dans le calendrier des vacances | 9 h |
| 20 | Cours | aucune | calendrier de l'emploi du temps, décalage -60 |

Un jour sans cours, la règle « Cours » ne donne rien et l'heure par défaut s'applique.

### Coucher la veille d'un jour d'école

Règle pour le coucher, jour regardé **Lendemain**, toutes les conditions : le jour est ouvré, et aucun événement n'est en cours dans le calendrier des vacances. Heure : 21 h.

### Jours de jeûne

Avec une intégration comme Muslim Calendar, qui donne l'imsak du jour et celui du lendemain :

- condition d'entité : le capteur de Ramadan, état attendu `on`, attribut pour aujourd'hui `fasting_today`, attribut pour demain `fasting_tomorrow` ;
- heure de lever : les capteurs d'imsak du jour et du lendemain, décalage -30.

Placez cette règle en premier. Pour d'autres jours de jeûne, ajoutez une règle avec l'entité qui les indique.

## Entités

Les capteurs de lever et de coucher ont ces attributs :

| Attribut | Contenu |
|---|---|
| `time` | heure locale, par exemple `07:30` |
| `reason` | `override` (exception), `rule` (règle) ou `default` (défaut) |
| `rule` | nom de la règle |
| `rhythm` | rythme qui a donné l'heure, lui-même ou un parent |
| `skipped_rules` | règles ignorées et raison |

Raisons : `condition_unavailable` (condition illisible), `time_unavailable` (entité d'heure illisible), `no_time` (pas d'heure pour ce jour).

Une heure atteinte reste affichée cinq secondes, pour que les déclencheurs fonctionnent, puis laisse place à la suivante. Elle ne change plus si sa source change ensuite, sauf avec une exception.

## Actions

Vérifier les règles sur deux semaines, dans **Outils de développement > Actions** :

```yaml
action: daily_rhythm.get_schedule
data:
  config_entry_id: IDENTIFIANT_DU_RYTHME
  days: 14
```

Se lever plus tôt un jour donné, puis revenir aux règles :

```yaml
action: daily_rhythm.set_override
data:
  config_entry_id: IDENTIFIANT_DU_RYTHME
  date: "2027-03-12"
  wake: "05:30"
```

```yaml
action: daily_rhythm.clear_override
data:
  config_entry_id: IDENTIFIANT_DU_RYTHME
  date: "2027-03-12"
```

L'éditeur visuel propose la liste des rythmes et remplit l'identifiant.

## Automatisations

Éteindre une chambre au coucher :

```yaml
triggers:
  - trigger: time
    at: sensor.chambre_coucher
actions:
  - action: light.turn_off
    target:
      area_id: chambre
```

N'autoriser l'éclairage qu'en journée :

```yaml
conditions:
  - condition: state
    entity_id: binary_sensor.chambre_nuit
    state: "off"
```

Les intégrations qui acceptent une entité de type date et heure peuvent lire ces capteurs directement.
