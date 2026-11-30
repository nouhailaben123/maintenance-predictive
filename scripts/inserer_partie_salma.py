"""Remplace la section « Partie de ABEN Salma » du README par son contenu.

Usage, à la racine du dépôt :
    python scripts/inserer_partie_salma.py

Une sauvegarde est créée dans README.md.bak. Le niveau des titres (# ## ###) est
déduit de ceux des autres parties du README.
"""
import re
import sys
from pathlib import Path

TEMPLATE = r'''{P} Partie de ABEN Salma : dashboard, Docker Compose, supervision et test de bout en bout

Partie de ABEN Salma : dashboard, déploiement avec Docker Compose, Prometheus et Grafana, test de bout en bout.

{S} 10. Dashboard

{U} 10.1. Présentation

Page web unique, `dashboard/index.html` (HTML, JavaScript, Chart.js 4.4.1), servie par un conteneur Nginx (`nginx:alpine`). Elle ne lit jamais la base : elle appelle seulement la query-api, en lecture seule. Elle se rafraîchit toute seule toutes les 5 secondes.

Port : 8080. Adresse : http://localhost:8080

{U} 10.2. Écrans

| Écran | Contenu |
|---|---|
| Machines | 4 compteurs (OK, Attention, Critique, Silencieuse) et une carte par machine : identifiant, type, état déclaré (en marche, au ralenti, arrêtée), score de santé, 4 valeurs en direct (température, vibration, consommation électrique, vitesse de rotation), raisons de l'état en français, ancienneté de la dernière mesure |
| Détail d'une machine (clic sur une carte) | 4 valeurs actuelles, 4 courbes (60 dernières mesures) et courbe du score de santé (30 dernières minutes) |
| Alertes | Tableau filtrable par machine, gravité et statut : date de création, machine, type, gravité, statut, date de résolution |
| État du système | Liens vers le tableau Grafana (http://localhost:3000/d/etat-systeme) et vers les cibles de Prometheus (http://localhost:9090/targets) |

{U} 10.3. Données lues

Le dashboard appelle la query-api sur http://localhost:8002 (le port publié par Docker Compose).

| Route | Usage |
|---|---|
| `GET /machines` | Écran Machines : état, score, raisons, dernière mesure |
| `GET /machines/{id}/measurements?limit=60` | Courbes de mesures du détail |
| `GET /machines/{id}/health?minutes=30` | Courbe du score de santé |
| `GET /alerts` | Écran Alertes |

{U} 10.4. Réglages

Trois constantes en haut du script de `dashboard/index.html` :

| Constante | Rôle | Défaut |
|---|---|---|
| `USE_FAKE` | `true` : données de démonstration, sans query-api | `false` |
| `API_URL` | Adresse de la query-api | `http://localhost:8002` |
| `REFRESH_MS` | Période de rafraîchissement, en millisecondes | `5000` |

{U} 10.5. Choix de conception

- **Une seule page, sans outil de compilation** : un fichier HTML servi tel quel par Nginx, facile à relire et à déployer.
- **Période de 5 secondes** : c'est celle du battement du monitoring (partie 8.3) ; rafraîchir plus vite n'apporterait rien.
- **États en couleur** : OK (vert), WARN (orange, « Attention »), CRIT (rouge, « Critique »), SILENT (gris, « Silencieuse »).
- **Raisons lisibles** : les valeurs de `reasons` du contrat sont traduites en français (`temperature_crit` : « Température critique », `<métrique>_zscore` : « ... anormale (écart statistique) », `no_data>15s` : « Aucune donnée depuis plus de 15 s »). Une raison inconnue est affichée telle quelle.
- **Gravité des alertes** : la base renvoie `warning` et `critical` ; le dashboard les affiche « Attention » et « Critique » et filtre sur ces deux niveaux.
- **Panne de l'API** : un bandeau rouge signale que les données peuvent être obsolètes, la page ne plante pas.
- **Machine sans mesure ou sans score** : la query-api renvoie alors des valeurs `null` ; la machine s'affiche « Silencieuse » avec « — » à la place des valeurs.
- **Sécurité de l'affichage** : tout texte venant de l'API est inséré avec `textContent`, jamais comme du HTML, pour éviter l'injection de code.

{U} 10.6. Modifier et tester en local

Le dossier `dashboard/` est monté en lecture seule dans le conteneur Nginx : après une modification de `index.html`, rechargez la page avec Ctrl+F5, sans reconstruire d'image. Pour travailler sans les autres services, mettre `USE_FAKE` à `true`.

{U} 10.7. Limites

- La bibliothèque Chart.js est chargée depuis un CDN (cdnjs) : une connexion Internet est nécessaire pour afficher les courbes.
- Le rafraîchissement par interrogation régulière (pas de mise à jour poussée par le serveur).
- Pas d'authentification : le dashboard et la query-api (CORS ouvert) sont prévus pour une démonstration locale.
- Le type de machine est celui de la table `machines` (`default` pour les machines simulées).

{S} 11. Docker Compose

{U} 11.1. Présentation

Le fichier `docker-compose.yml`, à la racine, lance l'ensemble de la plateforme avec `docker compose up -d --build` : 12 services, dont `rabbitmq-init` qui s'arrête après avoir créé les exchanges et les files. Compose crée un réseau commun où les services se joignent par leur nom (par exemple `rabbitmq:5672`). Les identifiants viennent du fichier `.env` (variables `${...}`). Les schémas sont dans `docs/architecture.md`.

{U} 11.2. Ordre de démarrage

| Service | Attend | Condition |
|---|---|---|
| `rabbitmq-init` | `rabbitmq` | `service_healthy` |
| `ingestion-service` | `rabbitmq`, `rabbitmq-init` | `service_healthy`, `service_completed_successfully` |
| `monitoring-service`, `storage-service`, `alert-service` | `rabbitmq`, `rabbitmq-init`, `postgres` | `service_healthy`, `service_completed_successfully`, `service_healthy` |
| `query-api` | `postgres` | `service_healthy` |
| `machine-simulator` | `ingestion-service` | `service_healthy` |
| `prometheus` | `rabbitmq` | `service_healthy` |
| `grafana` | `prometheus` | démarré |
| `dashboard`, `postgres`, `rabbitmq` | rien | |

{U} 11.3. Healthchecks

| Service | Test | Réglage |
|---|---|---|
| `rabbitmq` | `rabbitmq-diagnostics -q ping` | toutes les 10 s, 10 essais, 20 s avant le premier |
| `postgres` | `pg_isready` sur l'utilisateur et la base du `.env` | toutes les 5 s, 10 essais |
| `ingestion-service` | requête HTTP `GET /docs` faite avec Python (l'image `python:3.12-slim` n'a pas `curl`) | toutes les 5 s, 10 essais, 10 s avant le premier |

Un service n'est déclaré `healthy` que lorsque son test réussit : Compose ne lance donc pas les services qui en dépendent avant qu'il réponde vraiment.

{U} 11.4. Redémarrage et persistance

- `restart: unless-stopped` sur tous les services sauf `rabbitmq-init`, qui ne s'exécute qu'une fois (`restart: "no"`). Après l'arrêt puis le redémarrage du poste, la plateforme est repartie sans intervention.
- Deux volumes conservent les données : `rabbitmq_data` (messages et configuration) et `pgdata` (base PostgreSQL).
- Fichiers de configuration montés en lecture seule : `db/init.sql`, `infra/rabbitmq/definitions.json`, `infra/prometheus/prometheus.yml`, `infra/grafana/provisioning`, `dashboard/`.

{U} 11.5. Limites

- `monitoring-service`, `storage-service`, `alert-service`, `query-api`, `machine-simulator`, `prometheus` et `grafana` n'ont pas de healthcheck (la query-api expose pourtant `/healthz`).
- Une seule instance par service : la tolérance aux pannes repose sur le redémarrage automatique et sur les files RabbitMQ, pas sur la réplication.

{S} 12. Prometheus et Grafana

{U} 12.1. Prometheus

Image `prom/prometheus:v2.55.1`, port 9090, configuration dans `infra/prometheus/prometheus.yml`. Il relève les métriques toutes les 5 secondes, sur trois cibles :

| Tâche (`job`) | Cible | Contenu |
|---|---|---|
| `monitoring-service` | `monitoring-service:9102/metrics` | Métriques `monitoring_*` (partie 8.6) |
| `rabbitmq` | `rabbitmq:15692/metrics` | Totaux de RabbitMQ (une seule série pour toutes les files) |
| `rabbitmq-queues` | `rabbitmq:15692/metrics/detailed` (familles `queue_coarse_metrics` et `queue_consumer_count`) | Une série par file : `rabbitmq_detailed_queue_messages_ready` et `rabbitmq_detailed_queue_consumers` |

La troisième tâche existe parce que les métriques de la deuxième ne donnent que des totaux. Vérification : http://localhost:9090/targets doit montrer les trois cibles à l'état UP.

{U} 12.2. Grafana

Image `grafana/grafana:11.3.0`, port 3000, utilisateur `admin`, mot de passe `admin` par défaut (ou la variable `GRAFANA_PASSWORD` du `.env`). La configuration est dans `infra/grafana/provisioning/` : la source de données Prometheus et le tableau de bord sont créés au démarrage, sans manipulation dans l'interface. Le tableau « État du système » (http://localhost:3000/d/etat-systeme, rafraîchi toutes les 5 s, 30 dernières minutes) contient 9 panneaux :

| Panneau | Métrique | Ce qu'il montre |
|---|---|---|
| Cibles de métriques en marche | `sum(up)` | Combien de sources Prometheus répondent (3 attendues) |
| Messages dans q.dead | `rabbitmq_detailed_queue_messages_ready{queue="q.dead"}` | Messages invalides |
| Trous de seq détectés | `monitoring_seq_gaps_total` | Mesures perdues |
| Mesures rejetées | `monitoring_measures_rejected_total` | Messages refusés par le monitoring |
| Messages en attente par file | `rabbitmq_detailed_queue_messages_ready` | Une courbe par file : permet de voir une file s'accumuler quand son consommateur est arrêté |
| Consommateurs par file | `rabbitmq_detailed_queue_consumers` | Qui lit chaque file |
| Mesures traitées par minute | `rate(monitoring_measures_processed_total[1m])` | Débit du monitoring |
| Événements de santé par minute, par état | `rate(monitoring_health_events_published_total[1m])` par `state` | Répartition OK, WARN, CRIT, SILENT |
| Score de santé par machine | `monitoring_health_score` | Une courbe par machine |

{U} 12.3. Limites

- L'historique de Prometheus n'est pas conservé (pas de volume) : il repart de zéro quand le conteneur est recréé.
- Grafana affiche l'état du système mais n'envoie pas d'alertes.
- Mot de passe Grafana par défaut : à changer avant tout usage autre qu'une démonstration locale.

{S} 13. Test de bout en bout

{U} 13.1. Présentation

`tests/e2e/e2e_surchauffe.py` vérifie qu'une panne traverse toute la chaîne : il injecte une surchauffe sur M-01 dans le simulateur, puis suit le résultat à travers le monitoring, le service d'alertes, la base et la query-api. Il n'utilise que la bibliothèque standard de Python : rien à installer.

{U} 13.2. Contrôles effectués

| # | Contrôle | Comment |
|---|---|---|
| 1 | M-01 existe dans le simulateur | `GET /machines` sur le simulateur |
| 2 | M-01 est à l'état OK avant le test | `resume`, puis attente de l'état OK (90 s au plus) |
| 3 | L'état passe à WARN ou CRIT | Interrogation de la query-api toutes les 2 s |
| 4 | Une alerte de température est créée | Nouvelle alerte `temperature` pour M-01 (60 s au plus) |
| 5 | L'alerte est active et a une gravité | Statut `active`, délai de création mesuré |
| 6 | M-01 revient à l'état OK après le `resume` | Interrogation de la query-api |
| 7 | Les alertes créées sont résolues | Statut `resolved` (90 s au plus) |

Le `resume` est exécuté dans tous les cas, même si un contrôle a échoué : la machine n'est jamais laissée en panne.

{U} 13.3. Lancement

Les services doivent tourner (`docker compose up -d`). À la racine du dépôt :

```
python tests/e2e/e2e_surchauffe.py
```

Le script affiche une ligne `[OK]` ou `[ÉCHEC]` par contrôle, les délais mesurés, et se termine par `N/7 contrôles réussis`. Code de sortie : 0 si tout réussit, 1 sinon. Variables facultatives :

| Variable | Rôle | Défaut |
|---|---|---|
| `SIMULATOR_URL` | Adresse du simulateur | `http://localhost:8001` |
| `API_URL` | Adresse de la query-api | `http://localhost:8002` |
| `MACHINE` | Machine testée | `M-01` |
| `TIMEOUT_S` | Délai maximal d'attente de chaque étape | `180` |

{U} 13.4. Résultats

| Exécution | Changement d'état | Alerte créée après | Retour à OK après le resume | Résultat |
|---|---|---|---|---|
| 1 | ... | ... | ... | .../7 |
| 2 | ... | ... | ... | .../7 |
| 3 | ... | ... | ... | .../7 |

Ces délais additionnent plusieurs durées : le changement d'état du monitoring (WARN en 4 à 9 s, partie 9.2), le filtre `MIN_WARN_SEC` du service d'alertes (partie 5.2), le battement de 5 s du monitoring et l'interrogation de la query-api toutes les 2 s par le test.

{U} 13.5. Limites

- Un seul scénario automatisé (surchauffe) ; les autres pannes sont couvertes par `scripts/scenarios/run_scenarios.py` (partie 9) et jouées à la main.
- Le test pilote M-01 : ne pas le lancer pendant qu'un autre test utilise la même machine.
- Les délais sont mesurés depuis le poste qui lance le test, à 2 s près.
'''

readme = Path("README.md")
if not readme.exists():
    sys.exit("README.md introuvable : lancez le script à la racine du dépôt.")
raw = readme.read_bytes().decode("utf-8")
eol = "\r\n" if "\r\n" in raw else "\n"
lines = raw.splitlines()

start = next((i for i, l in enumerate(lines) if re.match(r"^#+\s+Partie de ABEN Salma", l)), None)
if start is None:
    sys.exit("Titre « Partie de ABEN Salma » introuvable dans README.md : rien n'a été modifié.")
end = next((i for i in range(start + 1, len(lines)) if re.match(r"^#+\s+Structure du d", lines[i])), None)
if end is None:
    sys.exit("Titre « Structure du dépôt » introuvable après votre partie : rien n'a été modifié.")

def level(pattern, default):
    for l in lines:
        m = re.match(pattern, l)
        if m:
            return len(m.group(1))
    return default

part = len(re.match(r"^(#+)", lines[start]).group(1))
sect = level(r"^(#+)\s+9\.\s", part + 1)
sub = level(r"^(#+)\s+9\.1\.", sect + 1)
text = TEMPLATE.replace("{P}", "#" * part).replace("{S}", "#" * sect).replace("{U}", "#" * sub)

Path("README.md.bak").write_bytes(raw.encode("utf-8"))
new = lines[:start] + text.rstrip("\n").splitlines() + [""] + lines[end:]
readme.write_bytes((eol.join(new) + eol).encode("utf-8"))
print(f"Section remplacée (lignes {start + 1} à {end}). Niveaux de titres : partie {part}, sections {sect}, sous-sections {sub}.")
print("Sauvegarde : README.md.bak. Vérifiez avec : git diff README.md")
