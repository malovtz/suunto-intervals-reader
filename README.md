# suunto-intervals-reader

Lecteur **en lecture seule** des courses enregistrées avec une montre Suunto et synchronisées sur
[Intervals.icu](https://intervals.icu). Il rassemble les sorties récentes dans un fichier JSON propre, où
chaque mesure indique d'où elle vient, pour alimenter un journal d'entraînement et des analyses.

## Le problème

Une montre Suunto envoie ses activités vers Intervals.icu, qui les expose par une API. Mais toutes les valeurs
ne sont pas celles de la montre : Intervals.icu **recalcule** notamment le dénivelé et les altitudes à partir
du flux d'altitude, et le résultat diffère souvent de ce qu'affiche la montre. Dans un journal, on ne sait
alors plus quel chiffre croire, ni d'où il sort.

## L'idée

Plutôt que de faire confiance à un seul chiffre, le script va chercher chaque mesure à la source la plus
fiable disponible, et **le note à côté de la valeur** :

1. **API Intervals.icu** : distance, durées, vitesses, allures et fréquence cardiaque des activités récentes.
2. **Fichier FIT original de la montre** : pour le dénivelé (ascension, descente) et les altitudes
   minimale et maximale, le script télécharge le fichier brut enregistré par la Suunto et lit les **totaux
   de session** calculés par la montre elle-même, sans additionner les tours ni recalculer quoi que ce soit.
3. **Corrections manuelles** : pour une valeur visible uniquement dans l'application Suunto (comme la FC
   de récupération), un fichier local permet de la renseigner. Elle est alors marquée « saisie manuelle ».

<<<<<<< HEAD
Le résultat contient, pour chaque activité, les mesures (`detail_metrics`) et leur provenance
(`detail_provenance`). Une valeur absente reste vide plutôt que d'être devinée.
=======
```bash
git clone https://github.com/<malovtz>/suunto-intervals-reader.git
cd suunto-intervals-reader
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```
>>>>>>> bdd51326a3b8abb18c342ce452558be16dd0908f

## Comment ça fonctionne

- Le script interroge Intervals.icu pour les **7 derniers jours**, sans remonter avant la date de début
  du suivi.
- Il ne garde que les **courses à pied** (route, trail, tapis) dont la source est **Suunto**, avec une
  distance et une durée valides. La durée retenue est le temps en mouvement, ou à défaut le temps total,
  et le résultat indique lequel a été utilisé.
- Pour chaque course, il lit le fichier FIT, ou réutilise le résultat d'un **cache local** s'il l'a déjà lu.
- Chaque lecture de FIT reçoit un **statut** (`ok`, `cached`, `elevation_not_in_original`, erreur réseau,
  erreur de décodage…), pour savoir pourquoi une valeur manque au lieu de la voir disparaître en silence.
- Le résultat peut être affiché ou enregistré dans un fichier JSON, accompagné d'un résumé court.

## Principes

- **Lecture seule** : rien n'est jamais modifié sur Intervals.icu, et le script ne contacte pas Strava.
- **Provenance explicite** : chaque chiffre dit d'où il vient (API, FIT original ou saisie manuelle).
- **Pas de données de position** : dans le fichier FIT, seuls les champs de résumé (ascension, descente,
  altitudes, temps) sont lus. Les traces GPS ne sont ni lues ni stockées.
- **Robustesse** : fichiers limités à 20 Mo, intégrité du FIT vérifiée (CRC), temps total de
  téléchargement plafonné à 25 secondes, fichiers écrits de façon atomique et lisibles par leur seul
  propriétaire.
- **Confidentialité** : la clé d'accès à Intervals.icu, les résultats, le cache, le journal personnel et
  les corrections manuelles restent sur l'ordinateur de l'utilisateur et ne font pas partie de ce dépôt.
  Le fichier `examples/journal-exemple.csv` montre seulement les colonnes du journal, avec des valeurs
  inventées.

## Contenu du dépôt

| Fichier | Rôle |
|---|---|
| `read-intervals.py` | Le script : interrogation de l'API, lecture des FIT, fusion des sources |
| `suunto-overrides.example.json` | Modèle du fichier de corrections manuelles |
| `examples/journal-exemple.csv` | Colonnes du journal d'entraînement, avec deux lignes fictives |
| `tests/` | Tests sans réseau ni donnée réelle : lecture des totaux FIT, conversions d'unités, cache, budget de temps, écriture des fichiers |
| `requirements.txt` | Bibliothèques utilisées (`fitdecode` pour les fichiers FIT, `pytest` pour les tests) |

## Limites

- La fenêtre est de 7 jours : une sortie plus ancienne qui n'a pas encore été lue ne sera pas récupérée.
- Le dénivelé n'est lu que si le fichier FIT contient une seule session. Sinon, il est laissé vide plutôt
  que deviné.
- Seules les activités Suunto sont prises en compte. Les autres montres et applications sont ignorées.
