# suunto-intervals-reader

Petit lecteur **en lecture seule** des courses Suunto synchronisées sur [Intervals.icu](https://intervals.icu).
Il récupère les sorties des 7 derniers jours, lit le dénivelé directement dans le **fichier FIT original** de la montre,
et produit un fichier JSON propre, prêt à alimenter un journal d'entraînement (Google Sheets, application, analyses).

> Les données personnelles (journal, FC, clé API, résultats) ne sont **jamais** dans ce dépôt : voir [Confidentialité](#confidentialité).

## Pourquoi ce script

Intervals.icu recalcule certaines valeurs (dénivelé, altitudes) à partir du flux d'altitude, et elles diffèrent souvent de ce
qu'affiche la montre. Le script va donc chercher les **totaux de session du fichier FIT** (`total_ascent`, `total_descent`,
`enhanced_max_altitude`…) et indique pour **chaque mesure d'où elle vient** (`detail_provenance`).

Principes :
- **Lecture seule** : aucune écriture sur Intervals.icu, aucun contact avec Strava.
- **Provenance explicite** : chaque valeur porte sa source (API Intervals, FIT original ou saisie manuelle).
- **Pas de flux GPS stocké** : seuls les champs de résumé (ascension, descente, altitudes, temps) sont lus dans le FIT.
- **Robuste** : fichiers limités à 20 Mo, CRC du FIT vérifié, budget de 25 s pour les téléchargements, cache local.

## Installation

```bash
git clone https://github.com/<ton-compte>/suunto-intervals-reader.git
cd suunto-intervals-reader
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Puis enregistre ta clé API Intervals.icu (Intervals.icu → *Settings* → *Developer Settings* → *API key*) :

```bash
mkdir -p .local/intervals
nano .local/intervals/api-key.txt   # colle la clé, enregistre
```

Le dossier `.local/` est ignoré par git. Pour ranger la clé ailleurs : `export INTERVALS_API_KEY_FILE=/chemin/vers/cle.txt`.

## Utilisation

| Commande | Effet |
|---|---|
| `python read-intervals.py` | Affiche toutes les courses récentes en JSON |
| `python read-intervals.py --summary` | Écrit le résultat dans `latest-intervals.json` et affiche un résumé court |
| `python read-intervals.py --inspect-original i123456` | Montre les champs de session du FIT d'une activité (diagnostic) |

Code de sortie `0` si tout va bien, `1` sinon (`missing_key`, `http_error`, `network_error`…).

### Exemple de résultat (résumé)

```json
{"status": "ok", "data_file": ".../latest-intervals.json", "count": 2,
 "activity_ids": ["i000000001", "i000000002"],
 "original_file_status": {"i000000001": "cached", "i000000002": "ok"}}
```

`original_file_status` vaut `ok`, `cached`, `elevation_not_in_original`, `time_budget_exceeded`,
`original_http_<code>`, `original_network_error` ou `original_decode_error_<type>`.

## Réglages

En haut de `read-intervals.py` :
- `START_DATE` : aucune activité plus ancienne n'est lue (début du suivi).
- `TIMEZONE` : fuseau utilisé pour « aujourd'hui » (par défaut `Australia/Sydney`).

Seules les activités `source = SUUNTO` de type `Run`, `TrailRun` ou `VirtualRun` sont retenues.

### Corrections manuelles

Si une valeur n'existe que dans l'application Suunto (ex. FC de récupération), copie
`suunto-overrides.example.json` en `suunto-overrides.json` et remplis-le. Chaque correction est marquée
avec sa source dans `detail_provenance`. Ce fichier est ignoré par git.

## Structure

```
read-intervals.py               script principal
requirements.txt                dépendances (fitdecode, pytest)
suunto-overrides.example.json   modèle de corrections manuelles
examples/journal-exemple.csv    colonnes du journal Google Sheets, avec deux lignes fictives
tests/                          tests hors-ligne (pas de réseau, pas de données réelles)
```

## Tests

```bash
python -m pytest
```

Les tests n'appellent jamais Intervals.icu : ils vérifient la lecture des totaux FIT, les conversions
(m/s → km/h, allure en s/km), le cache, le budget de temps et l'écriture des fichiers en mode privé (`600`).

## Confidentialité

Ignorés par git (`.gitignore`) :
- la clé API (`.local/`, `.env`) ;
- les résultats et caches (`latest-intervals.json`, `original-elevation-cache.json`) ;
- le journal personnel et les fichiers d'activité (`*.fit`, `*.gpx`, exports du journal) ;
- les corrections manuelles (`suunto-overrides.json`).

Le fichier `examples/journal-exemple.csv` ne contient que des valeurs inventées.

## Limites connues

- Fenêtre fixe de 7 jours : une sortie plus ancienne non encore lue ne sera pas récupérée.
- Le dénivelé n'est lu que si le FIT contient **une seule** session (sinon `ambiguous_session_count`).
- `vendor/` peut contenir une copie locale de `fitdecode` ; sinon la version installée par `pip` est utilisée.
