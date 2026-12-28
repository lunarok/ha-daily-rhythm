# Daily Rhythm

<img src="custom_components/daily_rhythm/brand/icon.png" alt="" width="96">

**Français** · [English](README.md)

Une intégration Home Assistant qui calcule l'heure de lever et l'heure de coucher de chaque foyer, pièce ou personne. L'éclairage, les stores, l'alarme ou le chauffage partagent alors les mêmes heures, au lieu d'avoir chacun les leurs.

- **Règles ordonnées** : jours de la semaine, jours ouvrés, calendriers, dates, état d'une entité.
- **Heures fixes ou variables** : 7 h, ou « une heure avant le premier cours », ou « 30 minutes avant l'aube ».
- **Combiner et borner les heures** : « l'aube ou 7 h, le plus tôt, mais jamais avant 6 h » ([exemples](docs/guide.fr.md#combiner-et-borner-les-heures)).
- **Héritage** : une pièce suit le foyer, sauf pour ce que vous précisez.
- **Le lendemain compte** : un coucher plus tôt la veille d'un jour d'école.
- **Exceptions** : un seul jour change, sans toucher aux règles.

## Installation

Nécessite Home Assistant 2026.3 ou plus récent.

1. Dans HACS, ouvrez le menu, puis **Dépôts personnalisés**. Ajoutez `https://github.com/lunarok/ha-daily-rhythm` avec le type **Intégration**.
2. Installez **Daily Rhythm**, puis redémarrez Home Assistant.
3. Dans **Paramètres > Appareils et services**, ajoutez **Daily Rhythm**.

## Entités

Chaque rythme est un appareil avec quatre entités.

| Entité | Contenu |
|---|---|
| Lever | Date et heure du prochain lever |
| Coucher | Date et heure du prochain coucher |
| Nuit | Allumé entre le coucher et le lever |
| Règle en vigueur | Règle qui donne le prochain changement (diagnostic) |

Les capteurs de lever et de coucher s'utilisent directement comme déclencheurs d'heure :

```yaml
triggers:
  - trigger: time
    at: sensor.maison_coucher
```

Pour la suite : le [guide d'utilisation](docs/guide.fr.md), avec des exemples, et le [journal des versions](CHANGELOG.md).

## Licence

[GPL-3.0](LICENSE)
