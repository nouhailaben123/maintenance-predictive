# maintenance-predictive

Plateforme distribuée de **maintenance prédictive** de machines industrielles (Projet 3 du module *Systèmes Répartis et Distribués*, 2026).

Des machines simulées envoient leurs mesures (température, vibration, consommation électrique, vitesse de rotation). Le système les stocke, calcule un **score de santé** par machine, déclenche des **alertes** et affiche l'état des machines et du système dans un tableau de bord. Chaque service tourne dans son propre conteneur Docker et communique par REST ou par RabbitMQ.

## Architecture

```mermaid
flowchart LR
  SIM[machine-simulator] -->|REST| ING[ingestion-service]
  ING -->|AMQP| MF((measures.fanout))
  MF --> QS[q.storage] --> STO[storage-service]
  MF --> QM[q.monitoring] --> MON[monitoring-service]
  MON --> HF((health.fanout))
  HF --> QA[q.alerts] --> ALE[alert-service]
  HF --> QH[q.health.store] --> STO
  STO --> PG[(PostgreSQL)]
  ALE --> PG
  PG --> API[query-api]
  API -->|REST| DASH[dashboard]
```

| Service | Rôle | Port |
|---|---|---|
| `machine-simulator` | Simule les machines ; permet d'injecter des pannes | 8001 |
| `ingestion-service` | Valide les mesures reçues en REST et les publie dans RabbitMQ | 8000 |
| `rabbitmq` | Messagerie : exchanges `measures.fanout` et `health.fanout`, file des messages invalides `q.dead` | 5672, 15672 (interface web) |
| `monitoring-service` | Garde une fenêtre glissante par machine, calcule le score de santé, publie des événements de santé | 9102 (métriques, interne) |
| `storage-service` | Enregistre les mesures et les scores dans PostgreSQL | - |
| `alert-service` | Crée une alerte au changement d'état, la résout au retour à la normale | - |
| `postgres` | Base de données | 5432 |
| `query-api` | API de lecture seule pour le tableau de bord | 8002 |
| `dashboard` | Interface web (HTML, JavaScript, Chart.js) servie par Nginx | 8080 |
| `prometheus` | Collecte les métriques du monitoring et de RabbitMQ | 9090 |
| `grafana` | Tableau de bord « État du système » | 3000 |

Les formats des messages, les noms des exchanges et des files sont décrits dans [`docs/contrat.md`](docs/contrat.md).

## Prérequis

- **Docker Desktop** (avec Docker Compose v2), démarré
- **Git**
- **Python 3** (seulement pour lancer les tests de bout en bout)
- Environ 3 Go d'espace disque pour les images

## Installation et lancement

```bash
git clone https://github.com/nouhailaben123/maintenance-predictive.git
cd maintenance-predictive
cp .env.example .env
docker compose up -d --build
docker compose ps
```

Le premier lancement télécharge et construit les images : comptez plusieurs minutes. Quand tout est prêt, `postgres` et `rabbitmq` sont `healthy`, `rabbitmq-init` est `Exited (0)` (il crée les exchanges et les files, puis s'arrête) et les autres services sont `Up`.

Le fichier `.env` contient les identifiants des services : modifiez les mots de passe de `.env.example` avant tout usage autre qu'une démonstration locale. Il n'est jamais envoyé sur GitHub.

## Utilisation

| Adresse | Contenu |
|---|---|
| http://localhost:8080 | Tableau de bord : machines, détail avec courbes, alertes |
| http://localhost:3000 | Grafana, tableau « État du système » (utilisateur `admin`, mot de passe `admin` par défaut, ou la variable `GRAFANA_PASSWORD` du `.env`) |
| http://localhost:9090/targets | Prometheus : état des sources de métriques |
| http://localhost:15672 | Interface de RabbitMQ (identifiants `RABBITMQ_USER` et `RABBITMQ_PASSWORD` du `.env`) |
| http://localhost:8002/docs | Documentation de la query-api |
| http://localhost:8001/docs | Documentation du simulateur |

### Provoquer une panne

Le simulateur pilote les machines `M-01`, `M-02` et `M-03`. Les modes sont `normal`, `idle`, `overheat`, `vibration_drift`, `stopped` et `sensor_cut`.

```bash
# Surchauffe de M-01 : la carte passe à l'orange ou au rouge et une alerte apparaît
curl -s -X POST http://localhost:8001/machines/M-01/mode/overheat

# Retour à la normale
curl -s -X POST http://localhost:8001/machines/M-01/resume
```

`stopped` et `sensor_cut` font cesser les mesures : la machine devient « Silencieuse » après environ 15 secondes. `vibration_drift` simule une dérive progressive de la vibration.

### Arrêter

```bash
docker compose down
```

Les données de PostgreSQL et de RabbitMQ sont conservées dans des volumes. N'utilisez pas `docker compose down -v` sauf si vous voulez tout effacer : sur certaines machines, RabbitMQ refuse ensuite de redémarrer (voir Dépannage).

## Tests

**Test de bout en bout** : injecte une surchauffe, vérifie le changement d'état, la création de l'alerte et le retour à la normale. Les services doivent tourner.

```bash
python tests/e2e/e2e_surchauffe.py
```

Il affiche une ligne par contrôle et les délais mesurés. Les scénarios de panne détaillés (arrêt du stockage, message invalide, faux positifs...) sont dans `scripts/scenarios/`, leurs résultats dans `docs/tests/`.

## Structure du dépôt

```
dashboard/           interface web (index.html)
db/init.sql          schéma et données de départ de PostgreSQL
docs/                contrat de messages, résultats des tests
infra/
  grafana/           provisioning : source de données et tableau de bord
  prometheus/        configuration de la collecte
  rabbitmq/          définitions des exchanges et des files
scripts/scenarios/   scénarios de panne automatisés
services/            un dossier par service (Dockerfile + code)
tests/e2e/           test de bout en bout
docker-compose.yml   lancement de l'ensemble
```

## Technologies

Python et FastAPI (services), RabbitMQ (messagerie asynchrone), PostgreSQL (stockage), Docker et Docker Compose (déploiement), Nginx, HTML, JavaScript et Chart.js (interface), Prometheus et Grafana (supervision).

## Dépannage

- **`db/init.sql` n'est pas pris en compte** : il ne s'exécute qu'au premier démarrage d'une base vide. Pour repartir d'une base vide, arrêtez les services (`docker compose down`), supprimez le volume (`docker volume ls` donne son nom, qui se termine par `_pgdata`, puis `docker volume rm NOM`) et relancez.
- **RabbitMQ échoue avec `eacces` après un `down -v`** (Windows) : dans PowerShell, `docker compose down`, puis `docker run --rm -v maintenance-predictive_rabbitmq_data:/d alpine chown -R 999:999 /d`, puis `docker compose up -d`.
- **Un port est déjà utilisé** : un autre programme occupe 3000, 5432, 8000, 8001, 8002, 8080 ou 9090. Arrêtez-le ou changez le port dans `docker-compose.yml`.
- **Windows, `docker-credential-desktop: executable file not found`** : supprimez la ligne `credsStore` du fichier `~/.docker/config.json`. Docker Desktop peut la remettre à chaque démarrage.

## Sécurité (environnement de démonstration)

Le projet est prévu pour une exécution locale. L'ingestion exige une clé d'API (`API_KEY` du `.env`). La query-api est en lecture seule, mais son CORS est ouvert à toutes les origines et Grafana utilise un mot de passe par défaut : ces deux points sont à durcir avant tout déploiement réel.

## Équipe

| Membre | Responsabilités |
|---|---|
| nouhailaben123 | Simulateur, ingestion, alertes, dépôt GitHub |
| Abdelhadi Elqourchi | Base de données, stockage, query-api |
| Maryam Ben Driouiche | RabbitMQ, monitoring, scénarios de panne |
| oizys19(Salma Aben) | Dashboard, Docker Compose, Prometheus et Grafana, test de bout en bout |
