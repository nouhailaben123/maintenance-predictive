# Résultats expérimentaux et reproduction

Partie de BEN DRIOUICHE Maryam. Ce dossier contient les résultats des scénarios de panne et de l'étude de réglage du monitoring. Le fonctionnement des scénarios est décrit dans la partie 9 du README ; les diagrammes de séquence sont dans [`../pannes.md`](../pannes.md).

## Fichiers

| Fichier | Contenu | Réglage du monitoring |
|---|---|---|
| `run1_complet_avant_correctifs.md` | Premier passage complet : scénarios 1, 2, 3, 4 (arrêt du stockage ignoré, service pas encore livré), 4 (arrêt du monitoring), 5 ; 3 essais chacun (26/11) | `Z_WARN` 3, référence sans les 10 dernières mesures, reconnexion plafonnée à 30 s |
| `run2_scenario5_apres_backoff.md` | Scénario 5 (RabbitMQ coupé, message invalide) après plafonnement de la reconnexion à 5 s (26/11) | idem, reconnexion 5 s |
| `run3_scenario2_apres_attente.md` | Scénario 2 (dérive de vibration) avec 70 s de fonctionnement normal avant l'injection (26/11) | `Z_WARN` 3, référence 10 |
| `run4_scenario4a_stockage.md` | Scénario 4 : arrêt du stockage 30 s, chaque mesure publiée retrouvée en base (26/11) | `Z_WARN` 3, référence 10 |
| `run5_faux_positifs_z3.md` | Scénario 6 : 30 min sans panne, 4 fausses alertes (27/11) | `Z_WARN` 3, référence 10 |
| `run6_faux_positifs_z35.md` | Scénario 6 : 30 min sans panne, 0 fausse alerte (29/11) | `Z_WARN` 3,5, référence 10 |
| `run7_derive_z35.md` | Scénario 2 avec `Z_WARN` 3,5 : dérive prévenue 2 fois sur 3 (29/11) | `Z_WARN` 3,5, référence 10 |
| `run8_derive_z35_skip20.md` | Scénario 2 : dérive prévenue 3 fois sur 3 (29/11) | `Z_WARN` 3,5, référence 20 (réglage retenu) |
| `run9_faux_positifs_z35_skip20.md` | Scénario 6 : 1 fausse alerte du détecteur ; mesure entachée d'un arrêt du système de 30 s (29/11) | `Z_WARN` 3,5, référence 20 |
| `ci-run1/` | Exécution n° 1 du workflow GitHub Actions (serveur ubuntu-latest, 4 processeurs, 16 Go) : 6 scénarios, 3 essais chacun, tous réussis ; performance du monitoring jusqu'à 1600 mesures/s (aucune saturation, borne basse) | `Z_WARN` 3,5, référence 20 (réglage retenu) |
| `ci-run2-a/` | Workflow GitHub Actions, exécution A : performance du monitoring jusqu'à saturation (1600 à 9600 mesures/s) ; plateau à environ 3 500 mesures/s ; scénarios 1 à 5 (1 essai) réussis | réglage retenu |
| `ci-run3-b/` | Workflow GitHub Actions, exécution B : monitoring limité à 0,25 processeur, paliers 100 à 1600 mesures/s (limite non atteinte) ; scénarios 1 à 5 (1 essai) réussis | réglage retenu |
| `reglage_compromis.png`, `reglage_avance.png` | Graphiques de l'étude de réglage (générés par `scripts/analysis/graphiques_reglage.py`, qui demande `matplotlib`) : compromis fausses alertes et détection des 16 réglages ; avance de la détection mesurée sur Docker | — |
| `PERFORMANCE_MONITORING.md` | Analyse de la performance du monitoring (méthode, tableaux, interprétation, place dans la chaîne de capacités, limites) | — |
| `ANALYSE.md`, `RESULTATS.md`, `results/` | Partie de ELQOURCHI Abdelhadi : tests de charge Locust (100, 500 et 1000 mesures/s, 1 à 3 instances du stockage) : analyse, tableau et CSV bruts. Scripts dans `tests/load/` | — |
| `simulation_reglage.md` | Étude hors ligne de 16 réglages avec le vrai moteur, et comparaison avec les mesures Docker | — |
| `scenarios_results.md` | Sortie brute du dernier lancement du script (écrasée à chaque exécution) : se référer aux fichiers `run*` | — |

Chaque fichier `run*` est une copie de `scenarios_results.md` faite juste après un lancement.

## Reproduire les expériences

Conditions : PC sur secteur, **veille désactivée** pendant les mesures longues (le script détecte un trou dans l'observation et invalide la mesure), aucun autre test en cours, tous les services démarrés (`docker compose up -d`).

Les scripts utilisent `pika` et `psycopg` : le plus simple est le venv du monitoring (partie 8.8 du README), ou `pip install -r scripts/requirements.txt`. Dans PowerShell, à la racine du dépôt :

```powershell
. .\scripts\dev_env.ps1

# Scénarios 1 à 5, 3 essais chacun (environ 45 minutes)
.\services\monitoring-service\venv\Scripts\python.exe scripts\scenarios\run_scenarios.py --runs 3

# Un scénario précis, par exemple la dérive de vibration
.\services\monitoring-service\venv\Scripts\python.exe scripts\scenarios\run_scenarios.py 2 --runs 3

# Fausses alertes : 30 minutes sans panne
.\services\monitoring-service\venv\Scripts\python.exe scripts\scenarios\run_scenarios.py 6 --minutes 30 --label "mon réglage"

# Performance du monitoring : débit maximal d'une instance (environ 5 minutes, sature le monitoring)
.\services\monitoring-service\venv\Scripts\python.exe scripts\scenarios\perf_monitoring.py

# Étude de réglage hors ligne (environ 3 minutes)
.\services\monitoring-service\venv\Scripts\python.exe scripts\analysis\simulation_reglage.py 6 300
```

Les scénarios 4 et 5 arrêtent réellement des conteneurs (relancés à la fin). Le script écrit `scenarios_results.md` : copiez-le sous un autre nom pour le conserver.

### Exécuter sans toucher à son poste : GitHub Actions

Le workflow `.github/workflows/experiences.yml` démarre toute la plateforme sur un serveur GitHub, lance les scénarios de panne et le test de performance, puis dépose les résultats dans un artefact. Dans l'onglet **Actions** du dépôt : **Expériences**, **Run workflow** (choix des scénarios, du nombre d'essais, du test de performance). Les tableaux s'affichent dans le résumé de l'exécution, et les fichiers (`scenarios_results.md`, `perf_monitoring.md`, `.csv`, `.png`, journaux, `environnement.txt`) sont dans l'artefact `resultats-experiences`. Les chiffres dépendent du serveur (nombre de processeurs, mémoire) : citer `environnement.txt` avec les résultats.

### Changer le réglage du monitoring pour une expérience

Les réglages sont des variables d'environnement du `monitoring-service` (liste en partie 8.4 du README). Pour en tester d'autres sans modifier le dépôt, créez à la racine un fichier `docker-compose.override.yml` (à ne pas commiter) :

```yaml
services:
  monitoring-service:
    environment:
      Z_WARN: "3.0"
      BASELINE_SKIP_LAST: "10"
```

Puis `docker compose up -d monitoring-service`, relancez la mesure, et supprimez le fichier à la fin (les valeurs par défaut du code reviennent après `docker compose up -d monitoring-service`).

## Données et reproductibilité

- **Données** : toutes les mesures sont synthétiques, générées par `machine-simulator` (bruit gaussien autour de 70 °C, 3,5 mm/s, 22 kW, 2980 tr/min). Aucune donnée tierce : rien à redistribuer. Les seuils et machines de départ sont dans `db/init.sql`.
- **Aléa** : le simulateur n'est pas initialisé avec une graine fixe : deux lancements donnent des délais différents (d'où les 3 essais et les intervalles donnés). L'étude hors ligne (`simulation_reglage.py`) utilise des graines fixes et donne les mêmes chiffres à chaque exécution.
- **État de départ** : les scénarios supposent une base vide ou récente et des files vides. Après un long fonctionnement, vider `q.dead` (`docker compose exec rabbitmq rabbitmqctl purge_queue q.dead`) évite de fausser la lecture du compteur de messages rejetés.
- **Précision** : délais mesurés à environ 0,5 s près ; le rattrapage à environ 5 s près (les statistiques de RabbitMQ se rafraîchissent toutes les 5 s).
