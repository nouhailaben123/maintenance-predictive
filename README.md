# maintenance-predictive

Plateforme distribuée de **maintenance prédictive** de machines industrielles (Projet 3 du module *Systèmes Répartis et Distribués*, 2026).

Des machines simulées envoient leurs mesures (température, vibration, consommation électrique, vitesse de rotation). Le système les stocke, calcule un **score de santé** par machine, déclenche des **alertes** et affiche l'état des machines et du système dans un tableau de bord. Chaque service tourne dans son propre conteneur Docker et communique par REST ou par RabbitMQ.

## Vidéo de démonstration

[Regarder ou télécharger la vidéo](https://github.com/nouhailaben123/maintenance-predictive/releases/tag/v1.0-demo) : surchauffe, dérive de vibration, machine silencieuse et arrêt du service de stockage.

## Sommaire

1. [Architecture](#architecture)
2. [Prérequis](#prérequis)
3. [Installation et lancement](#installation-et-lancement)
4. [Configuration](#configuration)
5. [Utilisation](#utilisation)
6. [Tests](#tests)
7. [Documentation détaillée par service](#documentation-détaillée-par-service)
   - [Partie de BENTALEB Nouhaila : entrée des données et alertes](#partie-de-bentaleb-nouhaila--entrée-des-données-et-alertes)
   - [Partie de ELQOURCHI Abdelhadi : base de données, stockage et query-api](#partie-de-elqourchi-abdelhadi--base-de-données-stockage-et-query-api)
   - [Partie de BEN DRIOUICHE Maryam : messagerie, monitoring et pannes](#partie-de-ben-driouiche-maryam--messagerie-monitoring-et-pannes)
   - [Partie de ABEN Salma : dashboard, Docker Compose, supervision et test de bout en bout](#partie-de-aben-salma--dashboard-docker-compose-supervision-et-test-de-bout-en-bout)
8. [Structure du dépôt](#structure-du-dépôt), [Technologies](#technologies), [Dépannage](#dépannage), [Sécurité](#sécurité-environnement-de-démonstration), [Équipe](#équipe)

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

Les formats des messages, les noms des exchanges et des files sont décrits dans [`docs/contrat.md`](docs/contrat.md). Les schémas d'architecture et de déploiement détaillés sont dans [`docs/architecture.md`](docs/architecture.md).

## Prérequis

- **Docker Desktop** (avec Docker Compose v2), démarré
- **Git**
- **Python 3.12 ou plus récent** (seulement pour les tests de bout en bout, les tests unitaires et les scénarios de panne)
- Environ 3 Go d'espace disque pour les images
- Une connexion Internet au premier lancement (téléchargement des images)

## Installation et lancement

Dans PowerShell (Windows) :

```powershell
git clone https://github.com/nouhailaben123/maintenance-predictive.git
cd maintenance-predictive
copy .env.example .env
docker compose up -d --build
docker compose ps
```

Dans un terminal bash (Linux, macOS) : remplacer `copy .env.example .env` par `cp .env.example .env`.

Le premier lancement télécharge et construit les images : comptez plusieurs minutes. Quand tout est prêt, `postgres` et `rabbitmq` sont `healthy`, `rabbitmq-init` est `Exited (0)` (il crée les exchanges et les files, puis s'arrête) et les autres services sont `Up`.

La base PostgreSQL est créée automatiquement au premier démarrage à partir de `db/init.sql`.

## Configuration

Le fichier `.env` (copié depuis `.env.example`) contient les identifiants lus par `docker-compose.yml` :

| Variable | Rôle | Valeur par défaut |
|---|---|---|
| `RABBITMQ_USER`, `RABBITMQ_PASSWORD` | Compte RabbitMQ | `admin`, `admin123` |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Compte et base PostgreSQL | `admin`, `admin123`, `maintenance` |
| `API_KEY` | Clé exigée par l'ingestion (en-tête `X-API-Key`) | `dev-key` |
| `GRAFANA_PASSWORD` | Mot de passe de Grafana (facultatif) | `admin` |

Ces valeurs ne conviennent qu'à une démonstration locale : modifiez-les avant tout autre usage. Le fichier `.env` n'est jamais envoyé sur GitHub. Si vous changez un mot de passe après un premier démarrage, il faut recréer le volume concerné (voir Dépannage). Les variables propres à chaque service (seuils, délais, ports) sont décrites dans sa partie, plus bas.

## Utilisation

| Adresse | Contenu |
|---|---|
| http://localhost:8080 | Tableau de bord : machines, détail avec courbes, alertes |
| http://localhost:3000 | Grafana, tableau « État du système » (utilisateur `admin`, mot de passe `admin` par défaut, ou la variable `GRAFANA_PASSWORD` du `.env`) |
| http://localhost:9090/targets | Prometheus : état des sources de métriques |
| http://localhost:15672 | Interface de RabbitMQ (identifiants `RABBITMQ_USER` et `RABBITMQ_PASSWORD` du `.env`) |
| http://localhost:8002/docs | Documentation de la query-api |
| http://localhost:8001/docs | Documentation du simulateur |
| http://localhost:8000/docs | Documentation de l'ingestion |

### Provoquer une panne

Le simulateur pilote les machines `M-01`, `M-02` et `M-03`. Les modes sont `normal`, `idle`, `overheat`, `vibration_drift`, `stopped` et `sensor_cut`.

```powershell
# Surchauffe de M-01 : la carte passe à l'orange ou au rouge et une alerte apparaît
curl.exe -X POST http://localhost:8001/machines/M-01/mode/overheat

# Retour à la normale
curl.exe -X POST http://localhost:8001/machines/M-01/resume
```

Sous bash, utiliser `curl -s` à la place de `curl.exe`.

`stopped` et `sensor_cut` font cesser les mesures : la machine devient « Silencieuse » après environ 15 secondes. `vibration_drift` simule une dérive progressive de la vibration.

### Arrêter

```powershell
docker compose down
```

Les données de PostgreSQL et de RabbitMQ sont conservées dans des volumes. N'utilisez pas `docker compose down -v` sauf si vous voulez tout effacer : sur certaines machines, RabbitMQ refuse ensuite de redémarrer (voir Dépannage).

## Tests

| Type | Commande | Détail |
|---|---|---|
| Tests unitaires de l'ingestion et des alertes | `python -m pytest -v` dans le dossier du service | Partie 6 |
| Tests unitaires du monitoring (14 tests) | `pytest` dans `services\monitoring-service` | Partie 8.7 |
| Tests unitaires du stockage (12 tests) et de la query-api (17 tests) | `python -m pytest -v` dans `services\storage-service`, puis `services\query-api` | Partie de ELQOURCHI Abdelhadi ; résultats dans `docs/tests/pytest_storage.txt` et `docs/tests/pytest_query_api.txt` |
| Test de bout en bout | `python tests/e2e/e2e_surchauffe.py` (les services doivent tourner) | Injecte une surchauffe, vérifie le changement d'état, l'alerte, le retour à la normale |
| Scénarios de panne | `python scripts/scenarios/run_scenarios.py --runs 3` | Partie 9 ; résultats dans `docs/tests/` |
| Performance du monitoring (débit maximal d'une instance) | `python scripts/scenarios/perf_monitoring.py` | Partie 9.4 ; analyse dans [`docs/tests/PERFORMANCE_MONITORING.md`](docs/tests/PERFORMANCE_MONITORING.md) |
| Tests de charge (Locust) | `bash tests/load/run_all.sh` (environ 12 minutes) | Ingestion et stockage, de 100 à 1000 mesures/s ; analyse dans [`docs/tests/ANALYSE.md`](docs/tests/ANALYSE.md) |
| Expériences sans solliciter son poste | Onglet **Actions** du dépôt, workflow « Expériences » | Partie 9.1 ; GitHub Actions |

Le test de bout en bout affiche une ligne par contrôle et les délais mesurés. L'index de tous les résultats et la manière de les reproduire sont dans [`docs/tests/README.md`](docs/tests/README.md). Les scénarios de panne (arrêt du stockage, arrêt du monitoring, RabbitMQ coupé, message invalide, fausses alertes) et leurs résultats chiffrés sont détaillés dans la partie 9 ; les diagrammes de séquence sont dans [`docs/pannes.md`](docs/pannes.md).

## Documentation détaillée par service

Chaque partie décrit le fonctionnement, les variables d'environnement, les choix de conception et le lancement en local sans Docker du ou des services concernés.

### Partie de BENTALEB Nouhaila : Entrée des données et alertes

Cette partie couvre trois services : `machine-simulator`, `ingestion-service` et `alert-service`, ainsi que leurs tests et les scénarios de démonstration.

## Sommaire de cette partie

1. [Architecture](#architecture)
2. [Prérequis](#prérequis)
3. [Installation et lancement](#installation-et-lancement)
4. [Configuration](#configuration)
5. [Utilisation](#utilisation)
6. [Tests](#tests)
7. [Documentation détaillée par service](#documentation-détaillée-par-service)
8. [Structure du dépôt](#structure-du-dépôt), [Technologies](#technologies), [Dépannage](#dépannage), [Sécurité](#sécurité-environnement-de-démonstration), [Équipe](#équipe)
---

## 1. Vue d'ensemble

### Architecture

```text
machine-simulator --REST--> ingestion-service --AMQP--> measures.fanout --> (stockage, monitoring)

                   (monitoring) --> health.fanout --> q.alerts --> alert-service --> table alerts
```

### Services concernés

| Service | Rôle | Port |
|:---|:---|:---:|
| `machine-simulator` | Génère les mesures des machines et injecte des pannes sur ordre. | 8001 |
| `ingestion-service` | Valide les mesures et les publie dans RabbitMQ. | 8000 |
| `alert-service` | Transforme les événements de santé en alertes. | Aucun |

Le format des messages est fixé dans `docs/contrat.md`.

Les scénarios d'arrêt du stockage, d'arrêt du monitoring et de message invalide sont décrits dans la partie de BEN DRIOUICHE Maryam (sections 7 à 9).

---

## 2. Lancement et configuration

Pour démarrer **toute la plateforme**, voir « Installation et lancement » en haut de ce document. Les commandes ci-dessous ne démarrent que les services de cette partie.

### 2.1. Démarrage partiel

```powershell
copy .env.example .env

docker compose up -d --build rabbitmq rabbitmq-init postgres ingestion-service machine-simulator alert-service

docker compose ps
```

**Résultat attendu :**

- RabbitMQ et PostgreSQL doivent être `healthy`.
- `rabbitmq-init` doit afficher `Exited (0)`.

### 2.2. Consulter les journaux

```powershell
docker compose logs -f machine-simulator

docker compose logs -f alert-service
```

### 2.3. Variables du fichier `.env`

| Variable | Utilisée par |
|:---|:---|
| `RABBITMQ_USER`, `RABBITMQ_PASSWORD` | Ingestion et alertes |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Alertes |
| `API_KEY` | Ingestion et simulateur |

---

## 3. Machine Simulator

Le `machine-simulator` simule des machines industrielles (`M-01`, `M-02`, `M-03` par défaut).

Chaque machine tourne dans son propre thread, avec son compteur `seq`, et envoie une mesure par seconde à l'ingestion. L'état de chaque machine se pilote par une petite API.

### Informations générales

| Propriété | Valeur |
|:---|:---|
| **Port** | `8001` |
| **Documentation interactive** | [http://localhost:8001/docs](http://localhost:8001/docs) |

### 3.1. Variables d'environnement

| Variable | Rôle | Défaut |
|:---|:---|:---|
| `INGESTION_URL` | Adresse de l'ingestion (dans Docker : `http://ingestion-service:8000`) | `http://localhost:8000` |
| `API_KEY` | Clé envoyée dans l'en-tête `X-API-Key` | `dev-key` |
| `MACHINES` | Machines, séparées par des virgules | `M-01,M-02,M-03` |
| `INTERVAL_S` | Secondes entre deux mesures d'une machine | `1.0` |

### 3.2. API de pilotage

| Méthode | Route | Effet |
|:---:|:---|:---|
| GET | `/machines` | Mode et dernier `seq` de chaque machine |
| POST | `/machines/{id}/mode/{mode}` | Change le mode d'une machine |
| POST | `/machines/{id}/resume` | Retour au mode `normal` |

**Codes d'erreur :**
- `404` : machine inconnue.
- `400` : mode invalide.

### 3.3. Modes de simulation

| Mode | Comportement |
|:---|:---|
| `normal` | Valeurs autour de 70 °C, 3,5 mm/s, 22 kW, 2980 tr/min. |
| `idle` | Machine en veille : puissance basse, 0 tr/min. |
| `overheat` | La température monte de 1,5 °C par mesure, jusqu'à +45 °C (franchit warn puis crit). |
| `vibration_drift` | La vibration monte de 0,05 mm/s par mesure (dérive lente). |
| `stopped` | La machine cesse d'émettre. |
| `sensor_cut` | Capteur coupé : la machine cesse d'émettre. |

**Remarque :** relancer un mode sur une machine déjà dans ce mode remet sa progression à zéro.

### 3.4. Exemples d'utilisation

```powershell
curl.exe localhost:8001/machines

curl.exe -X POST localhost:8001/machines/M-02/mode/overheat

curl.exe -X POST localhost:8001/machines/M-02/resume
```

### 3.5. Fiabilité du côté client

| Situation | Comportement |
|:---|:---|
| Identifiant d'une mesure | `message_id` (UUID) généré par le simulateur, jamais par l'ingestion. |
| Erreur réseau ou réponse 5xx | La **même mesure** (même `message_id`, même `seq`) est renvoyée avec un backoff de 0,5 s à 10 s. |
| Réponse 4xx (clé invalide, format refusé) | Pas de nouvel envoi : il échouerait de la même façon. |
| Machine arrêtée (`stopped`, `sensor_cut`) | `seq` n'avance pas : pas de trou artificiel à la reprise. |

**Résultat :** une panne ne crée ni trou dans les `seq`, ni doublon.

### 3.6. Lancer en local, sans Docker

```powershell
cd services\machine-simulator

python -m venv venv

.\venv\Scripts\activate

pip install -r requirements.txt

uvicorn simulator:app --port 8001
```

---

## 4. Ingestion Service

L'`ingestion-service` est la porte d'entrée du système. Il valide les mesures reçues en REST, les publie dans l'exchange `measures.fanout` de RabbitMQ et ne répond « accepté » qu'après la confirmation du broker.

### Informations générales

| Propriété | Valeur |
|:---|:---|
| **Port** | `8000` |
| **Documentation interactive** | [http://localhost:8000/docs](http://localhost:8000/docs) |

### 4.1. Variables d'environnement

| Variable | Rôle | Défaut |
|:---|:---|:---|
| `RABBITMQ_URL` | Adresse du broker | `amqp://admin:admin123@localhost:5672/` |
| `API_KEY` | Clé attendue dans l'en-tête `X-API-Key` | `dev-key` |

**Important :** dans Docker, l'hôte est `rabbitmq` (nom du service), jamais `localhost`.

### 4.2. Routes API

| Méthode | Route | Rôle |
|:---:|:---|:---|
| POST | `/measures` | Envoyer une mesure. |
| POST | `/measures/batch` | Envoyer de 1 à 500 mesures (`{"measures": [...]}`). |
| GET | `/health` | État du service. |

### 4.3. Codes de réponse HTTP

| Code | Signification |
|:---:|:---|
| `202` | Mesure publiée et confirmée par RabbitMQ. |
| `401` | Clé d'API absente ou invalide. |
| `422` | Format invalide : champ manquant, statut inconnu, `seq` négatif, `timestamp` sans fuseau. |
| `503` | RabbitMQ indisponible : le client doit réessayer. |

### 4.4. Exemple d'envoi d'une mesure

**Étape 1 : créer le fichier `m.json`**

```powershell
@'
{"message_id":"b1c9e0f2-7a4d-4c1e-9b3a-5d2f8e6a1c07","machine_id":"M-07","seq":1,
 "timestamp":"2026-11-20T10:15:00Z","status":"running",
 "values":{"temperature_c":71.4,"vibration_mms":3.8,"power_kw":22.6,"rpm":2980}}
'@ | Out-File -Encoding ascii m.json
```

**Étape 2 : envoyer la mesure**

```powershell
curl.exe -i -X POST localhost:8000/measures -H "X-API-Key: dev-key" -H "Content-Type: application/json" --data-binary "@m.json"
```

### 4.5. Choix de conception

| Sujet | Choix | Raison |
|:---|:---|:---|
| Fiabilité | Publisher confirms (`publisher_confirms=True`) | Le 202 n'est renvoyé qu'après la confirmation du broker : aucune mesure acceptée puis perdue. |
| Délais | 3 s pour la connexion, 5 s par publication | Répondre 503 plutôt que de rester bloqué ; la connexion est réinitialisée après une erreur. |
| Démarrage | Connexion à la première requête | Le service démarre même si RabbitMQ est arrêté. |
| Validation | Pydantic, `timestamp` avec fuseau (`AwareDatetime`) | Une mesure invalide est refusée en 422 et n'entre jamais dans RabbitMQ. |
| Messages | Persistants (`delivery_mode=2`), `message_id` conservé | Les messages survivent à un redémarrage du broker. |
| Sécurité | Clé d'API comparée en temps constant (`secrets.compare_digest`) | Résiste aux attaques par mesure du temps de réponse. |
| Partitionnement | `routing_key = machine_id` | Sans effet sur un fanout ; prépare un partitionnement par machine. |

Si un lot échoue en cours de route, le client renvoie tout le lot avec les mêmes `message_id` ; le stockage absorbe les doublons par `ON CONFLICT DO NOTHING`.

### 4.6. Lancer en local, sans Docker

```powershell
cd services\ingestion-service

python -m venv venv

.\venv\Scripts\activate

pip install -r requirements.txt

uvicorn main:app --port 8000
```

---

## 5. Alert Service

L'`alert-service` consomme les événements de santé de la file `q.alerts` (publiés par le monitoring) et gère la table `alerts` de PostgreSQL.

La notification est simulée par un message dans les journaux.

Le monitoring publie un événement par machine toutes les 5 secondes, donc le même état arrive répété. Le service n'alerte donc **qu'au changement d'état**.

### 5.1. Variables d'environnement

| Variable | Rôle | Défaut |
|:---|:---|:---|
| `RABBITMQ_URL` | Adresse du broker | `amqp://admin:admin123@localhost:5672/` |
| `POSTGRES_HOST`, `POSTGRES_PORT` | Serveur PostgreSQL | `localhost`, `5432` |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Accès à la base | `admin`, `admin123`, `maintenance` |
| `COOLDOWN_SEC` | Une alerte résolue depuis moins de N secondes est rouverte au lieu d'en créer une autre. | `30` |
| `MIN_WARN_SEC` | Durée minimale d'un `WARN` avant d'ouvrir une alerte (filtre les pics isolés). | `8` |

### 5.2. Règles de décision

| Événement reçu | Action |
|:---|:---|
| Même état que le précédent (battement) | Ignoré, sans accès à la base. |
| `WARN` ou `CRIT` | Ouvre une alerte active, ou change la sévérité de l'alerte existante. |
| `WARN` de moins de `MIN_WARN_SEC` secondes | Aucune alerte. |
| `WARN` sans raison (`reasons` vide) | Aucune alerte (suite d'un incident). |
| `CRIT` | Alerte immédiate, sans filtre de durée. |
| `SILENT` | Ouvre immédiatement une alerte de type `no_data`. |
| `OK` | Résout toutes les alertes actives de la machine. |
| Reprise après `SILENT` | Résout l'alerte `no_data`. |
| Alerte résolue depuis moins de `COOLDOWN_SEC` | Rouverte, sans nouvelle notification. |

**Déduction du type d'alerte à partir de `reasons[0]` :**

| Raison | Type d'alerte |
|:---|:---|
| `temperature_crit` | `temperature` |
| `vibration_zscore>3` | `vibration` |
| `no_data>15s` | `no_data` |

Une machine à l'état `declared_idle` ou `declared_stopped` n'est pas en alerte (état `OK` côté monitoring).

### 5.3. Table `alerts`

| Colonne | Contenu |
|:---|:---|
| `machine_id` | Machine concernée. |
| `type` | `temperature`, `vibration`, `power`, `rpm` ou `no_data`. |
| `severity` | `warning` ou `critical`. |
| `status` | `active` ou `resolved`. |
| `last_event_id` | Dernier événement de santé ayant modifié l'alerte. |
| `created_at`, `resolved_at` | Ouverture et résolution. |

Un **index unique partiel** sur `(machine_id, type) WHERE status = 'active'` garantit une seule alerte active par machine et par type, même avec plusieurs instances du service.

### 5.4. Consulter les alertes dans PostgreSQL

```powershell
docker compose exec postgres psql -P pager=off -U admin -d maintenance -c "select machine_id,type,severity,status,created_at,resolved_at from alerts order by id;"
```

Adaptez `-U` et `-d` aux valeurs de votre `.env`.

### 5.5. Journaux

Chaque changement produit une ligne de notification simulée.

| Exemple de journal | Signification |
|:---|:---|
| `NOTIFICATION [NOUVELLE] machine=M-02 type=temperature severity=warning` | Alerte ouverte. |
| `NOTIFICATION [CHANGEMENT] machine=M-02 type=temperature severity=critical` | Sévérité modifiée. |
| `NOTIFICATION [RESOLUE] machine=M-02 type=temperature severity=critical` | Alerte résolue. |

**Consulter les notifications :**

```powershell
docker compose logs --no-log-prefix alert-service | Select-String "NOTIFICATION"
```

Sous bash :

```bash
docker compose logs --no-log-prefix alert-service | grep NOTIFICATION
```

### 5.6. Gestion des erreurs

| Cas | Comportement |
|:---|:---|
| Événement illisible ou invalide | `nack` sans remise en file : le message part dans `q.dead`. |
| Base de données indisponible (erreur transitoire) | `nack` avec remise en file : le message est retraité au retour de la base. |
| Autre erreur de traitement | `nack` sans remise en file, vers `q.dead`. |
| Traitement réussi | `ack` manuel. |
| RabbitMQ indisponible | Reconnexion automatique toutes les 3 secondes. |

L'état mémorisé par machine n'est mis à jour qu'après la validation en base. Après un redémarrage il est vide, mais l'index unique et la recherche de l'alerte active évitent tout doublon.

### 5.7. Lancer en local, sans Docker

```powershell
cd services\alert-service

python -m venv venv

.\venv\Scripts\activate

pip install -r requirements.txt

python main.py
```

---

## 6. Tests

Les tests pytest ne nécessitent ni RabbitMQ ni PostgreSQL : le broker et la base sont simulés.

### 6.1. Exécution des tests

À répéter dans `services\ingestion-service`, `services\alert-service` et `services\machine-simulator`.

**Exemple pour l'ingestion :**

```powershell
cd services\ingestion-service

python -m venv venv

.\venv\Scripts\activate

pip install -r requirements.txt pytest httpx

python -m pytest -v
```

Répéter la même procédure dans les deux autres dossiers.

### 6.2. Fonctionnalités vérifiées

| Service | Domaine | Vérifications |
|:---|:---|:---|
| `ingestion-service` | Authentification | 401 sans clé ou avec une mauvaise clé, sur les deux routes. |
| `ingestion-service` | Cas nominal | 202 ; `routing_key`, `message_id` et mode persistant du message publié ; lot publié mesure par mesure. |
| `ingestion-service` | Validation | 422 sur un `timestamp` sans fuseau, un statut inconnu, un `seq` négatif, un UUID invalide, des valeurs hors bornes, un lot vide ou trop grand. |
| `ingestion-service` | Panne du broker | 503 si RabbitMQ est indisponible ou si la confirmation expire. |
| `alert-service` | Création | `CRIT` et `SILENT` immédiats ; `WARN` seulement après `MIN_WARN_SEC`. |
| `alert-service` | Anti-tempête | Battements répétés sans accès à la base ni notification. |
| `alert-service` | Cycle de vie | Escalade, désescalade, résolution sur `OK`, résolution de `no_data` à la reprise. |
| `alert-service` | Cooldown | Alerte récente rouverte sans nouvelle notification. |
| `alert-service` | Erreurs | Message illisible vers `q.dead` ; base arrêtée : message remis en file, une seule alerte après la reprise. |
| `machine-simulator` | Mesures | Format, `seq` croissant, `message_id` uniques, rampes de panne. |
| `machine-simulator` | Fiabilité | Même mesure renvoyée avec backoff plafonné à 10 s ; pas de renvoi sur 4xx. |
| `machine-simulator` | API | Changement de mode, 404 et 400 ; aucune émission en mode `stopped` ou `sensor_cut`. |

Un workflow GitHub Actions (`.github/workflows/ci.yml`) lance ces tests à chaque pull request.

---

### 6.3. Scénarios de démonstration

Ces scénarios montrent le comportement de l'entrée des données et des alertes sur la plateforme complète.

Ils s'exécutent à la main : le simulateur injecte les pannes, et on lit le résultat dans les journaux et dans PostgreSQL.

### 6.3.1. Présentation des scénarios

| N° | Scénario | Ce qu'il démontre | Durée |
|:---:|:---|:---|:---:|
| 1 | Surchauffe de M-02 | Une seule alerte par incident, de `warning` à `critical`, résolue au retour à la normale. | Environ 2 min |
| 2 | Dérive de vibration de M-03 | L'alerte statistique précède la limite fixe (partie prédictive). | Environ 3 min |
| 3 | Arrêt de M-01 | État `SILENT`, alerte `no_data`, résolue à la reprise. | Environ 1 min |
| 4 | Validation de l'ingestion | Réponses 401, 422 et 202. | Quelques secondes |
| 5 | RabbitMQ arrêté | 503, reprise du simulateur, aucune mesure perdue. | Environ 2 min |

### 6.3.2. Préparation des scénarios

La plateforme doit tourner : `docker compose ps` affiche tous les services `Up`.

Les commandes interrogent PostgreSQL avec les identifiants par défaut de `.env.example` (`admin`, `maintenance`) ; adaptez `-U` et `-d` si vous les avez modifiés.

**Définir deux fonctions utiles une seule fois dans le terminal :**

**PowerShell (Windows) :**

```powershell
function sql($q) { docker compose exec postgres psql -P pager=off -U admin -d maintenance -c $q }

function now { (Get-Date).ToUniversalTime().ToString("HH:mm:ss") }
```

**Bash (Linux, macOS) :**

```bash
sql() { docker compose exec postgres psql -P pager=off -U admin -d maintenance -c "$1"; }

now() { date -u +%H:%M:%S; }
```

Les heures de la base sont en UTC, comme celles que renvoie `now`.

Sous bash :
- Remplacez `Start-Sleep -Seconds N` par `sleep N`.
- Remplacez `curl.exe` par `curl -s`.

**Avant chaque scénario**, vérifiez qu'aucune alerte n'est active (sinon attendez une minute après un `resume`) :

```powershell
sql "select count(*) as alertes_actives from alerts where status='active';"
```

**Pour partir d'un historique vide (supprime toutes les alertes) :**

```powershell
sql "truncate alerts;"
```

---

### 6.3.3. Scénario 1 : Surchauffe de M-02

**Objectif :** montrer qu'une panne produit une seule alerte, dont la sévérité évolue.

**Étape 1 : injecter la surchauffe et attendre 40 secondes**

```powershell
now

curl.exe -X POST localhost:8001/machines/M-02/mode/overheat

Start-Sleep -Seconds 40
```

**Étape 2 : lire les alertes et les journaux**

```powershell
sql "select machine_id,type,severity,status,created_at from alerts where machine_id='M-02' order by id;"

docker compose logs --no-log-prefix alert-service | Select-String "NOTIFICATION"
```

**Résultats attendus :**

| Observation | Résultat attendu |
|:---|:---|
| Table `alerts` | Une seule ligne : `M-02 \| temperature \| critical \| active`. |
| Journaux | `NOUVELLE ... warning`, puis `CHANGEMENT ... critical` environ 11 s plus tard. |
| Tableau de bord ([http://localhost:8080](http://localhost:8080)) | M-02 passe en orange puis en rouge. |

La température monte de 1,5 °C par mesure vers la limite de 90 °C, ce qui explique les 11 secondes.

**Étape 3 : revenir à la normale et attendre une minute**

```powershell
now

curl.exe -X POST localhost:8001/machines/M-02/resume

Start-Sleep -Seconds 60

sql "select machine_id,type,severity,status,created_at,resolved_at from alerts where machine_id='M-02' order by id;"
```

**Résultats attendus :**

| Observation | Résultat attendu |
|:---|:---|
| Table `alerts` | La même ligne est `resolved`, avec `resolved_at` renseigné. |
| Nombre de lignes | Inchangé : aucune nouvelle alerte. |

La résolution n'est pas immédiate : la fenêtre glissante de 60 mesures du monitoring doit d'abord se vider.

---

### 6.3.4. Scénario 2 : Dérive de vibration de M-03

**Objectif :** montrer que le système alerte **avant** que la limite fixe soit franchie.

**Étape 1 : injecter la dérive et attendre 110 secondes**

```powershell
now

curl.exe -X POST localhost:8001/machines/M-03/mode/vibration_drift

Start-Sleep -Seconds 110
```

**Étape 2 : lire les scores de santé, puis les alertes**

```powershell
sql "select state, health_score, reasons, window_end from health_scores where machine_id='M-03' and state <> 'OK' and window_end > now() - interval '3 minutes' order by window_end;"

sql "select type,severity,status,created_at,resolved_at from alerts where machine_id='M-03' and created_at > now() - interval '3 minutes' order by id;"
```

**Résultats attendus :**

| Observation | Résultat attendu |
|:---|:---|
| Ordre des raisons dans `health_scores` | `vibration_zscore>3` **avant** `vibration_warn`, puis éventuellement `vibration_crit`. |
| Avance de l'alerte | Écart entre ces deux premières lignes (environ 35 s lors de nos mesures). |
| Table `alerts` | Une seule ligne `vibration` pour toute la dérive. |

**Étape 3 : arrêter la dérive**

```powershell
curl.exe -X POST localhost:8001/machines/M-03/resume
```

Sur une dérive lente, la fenêtre glissante s'adapte et le z-score peut retomber quelques secondes avant que la limite fixe ne prenne le relais.

Si le signal revient en moins de 30 secondes (`COOLDOWN_SEC`), l'alerte résolue est rouverte au lieu d'en créer une seconde : c'est pourquoi la table ne contient qu'une ligne.

---

### 6.3.5. Scénario 3 : Arrêt d'une machine (M-01)

**Objectif :** montrer la détection d'une machine qui n'envoie plus rien.

**Étape 1 : arrêter la machine et attendre 25 secondes**

```powershell
now

curl.exe -X POST localhost:8001/machines/M-01/mode/stopped

Start-Sleep -Seconds 25

sql "select machine_id,type,severity,status,created_at from alerts where machine_id='M-01' order by id;"
```

**Résultat attendu :**

| Observation | Résultat attendu |
|:---|:---|
| Table `alerts` | `M-01 \| no_data \| critical \| active`, créée environ 15 s après l'arrêt. |

Le mode `stopped` fait cesser l'émission : le monitoring ne reçoit plus rien et déclare la machine silencieuse après `SILENT_TIMEOUT_SEC` (15 s).

**Étape 2 : reprendre**

```powershell
now

curl.exe -X POST localhost:8001/machines/M-01/resume

Start-Sleep -Seconds 20

sql "select machine_id,type,severity,status,created_at,resolved_at from alerts where machine_id='M-01' order by id;"
```

**Résultat attendu :**

| Observation | Résultat attendu |
|:---|:---|
| Table `alerts` | L'alerte `no_data` est `resolved`. |

Le mode `sensor_cut` produit le même résultat.

---

### 6.3.6. Scénario 4 : Validation de l'ingestion

**Objectif :** montrer les trois réponses de l'ingestion à une requête non valide, mal authentifiée ou correcte.

**Préparation :** le fichier `m.json` est celui de la section 4.4.

Créer également une mesure dont le `timestamp` n'a pas de fuseau :

```powershell
@'
{"message_id":"b1c9e0f2-7a4d-4c1e-9b3a-5d2f8e6a1c08","machine_id":"M-07","seq":1,
 "timestamp":"2026-11-20T10:15:00","status":"running",
 "values":{"temperature_c":71.4,"vibration_mms":3.8,"power_kw":22.6,"rpm":2980}}
'@ | Out-File -Encoding ascii m_bad.json
```

**Les trois requêtes :**

```powershell
# 1. Sans clé d'API
curl.exe -i -X POST localhost:8000/measures -H "Content-Type: application/json" --data-binary "@m.json"

# 2. Timestamp sans fuseau
curl.exe -i -X POST localhost:8000/measures -H "X-API-Key: dev-key" -H "Content-Type: application/json" --data-binary "@m_bad.json"

# 3. Mesure valide
curl.exe -i -X POST localhost:8000/measures -H "X-API-Key: dev-key" -H "Content-Type: application/json" --data-binary "@m.json"
```

**Résultats attendus :**

| Requête | Réponse attendue |
|:---|:---|
| 1. Sans clé | `HTTP/1.1 401` |
| 2. Timestamp sans fuseau | `HTTP/1.1 422` |
| 3. Mesure valide | `HTTP/1.1 202` avec `{"status":"accepted", ...}` |

Une mesure refusée (401 ou 422) n'entre jamais dans RabbitMQ.

Les mêmes requêtes se testent depuis [http://localhost:8000/docs](http://localhost:8000/docs).

**Nettoyage :**

```powershell
Remove-Item m.json, m_bad.json
```

Sous bash :

```bash
rm m.json m_bad.json
```

---

### 6.3.7. Scénario 5 : RabbitMQ arrêté

**Objectif :** montrer qu'aucune mesure n'est acceptée puis perdue quand le broker tombe.

Ce scénario utilise le fichier `m.json` de la section 4.4.

**Étape 1 : arrêter RabbitMQ**

```powershell
now

docker compose stop rabbitmq

Start-Sleep -Seconds 15

docker compose logs --tail 10 --no-log-prefix machine-simulator

curl.exe -i -X POST localhost:8000/measures -H "X-API-Key: dev-key" -H "Content-Type: application/json" --data-binary "@m.json"
```

**Résultats attendus :**

| Observation | Résultat attendu |
|:---|:---|
| Journaux du simulateur | Lignes `retry` (erreur réseau ou 503), plus aucune ligne `-> 202` ; le délai augmente de 0,5 s à 10 s. |
| Requête directe sur l'ingestion | `HTTP/1.1 503` : jamais « accepté » sans confirmation du broker. |

**Étape 2 : redémarrer RabbitMQ**

```powershell
now

docker compose start rabbitmq

Start-Sleep -Seconds 45

docker compose ps

docker compose logs --tail 10 --no-log-prefix machine-simulator

sql "select machine_id, count(*) as n, max(seq) - min(seq) + 1 as attendu from measurements where timestamp > now() - interval '10 minutes' group by machine_id order by 1;"
```

**Résultats attendus :**

| Observation | Résultat attendu |
|:---|:---|
| Journaux du simulateur | Les lignes `-> 202` reprennent avec les mêmes `seq` (la mesure bloquée est renvoyée avec son `message_id` d'origine). |
| `docker compose ps` | Tous les services redeviennent `Up`. |
| Requête SQL | Pour chaque machine, `n` est égal à `attendu` : aucune mesure perdue. |

Si un service reste arrêté, `docker compose restart <service>` le relance.

La fenêtre de 10 minutes évite un faux écart si le simulateur a été redémarré, car `seq` repart alors à 1.

---

### 6.3.8. Remise à zéro entre deux démonstrations

Pour remettre toutes les machines en mode normal :

```powershell
curl.exe -X POST localhost:8001/machines/M-01/resume

curl.exe -X POST localhost:8001/machines/M-02/resume

curl.exe -X POST localhost:8001/machines/M-03/resume
```

Attendez une minute avant le scénario suivant : la fenêtre glissante du monitoring doit retrouver un état normal.

---

**Fin de la partie de BENTALEB Nouhaila : Entrée des données et alertes.**
### Partie de ELQOURCHI Abdelhadi : base de données, stockage et query-api

#### Base de données (`db/init.sql`)

##### Présentation

PostgreSQL 16. Le schéma est créé par `db/init.sql`, monté dans `/docker-entrypoint-initdb.d/` du service `postgres`. PostgreSQL n'exécute ce script qu'au **premier démarrage sur un volume vide** : pour appliquer une modification, il faut recréer le volume (une seule fois, et prévenir l'équipe) :

```powershell
docker compose down
docker volume rm maintenance-predictive_pgdata
docker compose up -d
```

Ne jamais utiliser `docker compose down -v` : l'option efface aussi les données de RabbitMQ.

##### Tables

| Table | Contenu | Contraintes et index |
|---|---|---|
| `machines` | `machine_id`, `type` | clé primaire `machine_id` ; données de départ : M-01 à M-05, type `default` |
| `measurements` | une ligne par mesure : `message_id`, `machine_id`, `seq`, `timestamp`, `status`, `temperature_c`, `vibration_mms`, `power_kw`, `rpm`, `received_at` | `message_id` UNIQUE ; index `(machine_id, timestamp)` ; `received_at` = heure d'insertion (défaut `now()`) |
| `thresholds` | limites par type de machine et par métrique : `warn_min`, `warn_max`, `crit_min`, `crit_max` | clé primaire `(machine_type, metric)` ; valeurs du type `default` : température 80 / 90, vibration 6 / 8, puissance 30 / 35, vitesse 2500 à 3500 / 2000 à 4000 |
| `health_scores` | un événement de santé : `event_id`, `machine_id`, `state`, `health_score`, `reasons` (JSON), `samples`, `window_end`, `received_at` | `event_id` UNIQUE ; index `(machine_id, window_end)` |
| `alerts` | `machine_id`, `type`, `severity`, `status` (`active` ou `resolved`), `created_at`, `resolved_at`, `last_event_id` | index unique partiel `one_active_alert` sur `(machine_id, type)` pour `status = 'active'` : une seule alerte active par machine et par type |

Le rôle SQL `monitoring_ro` est créé avec le droit `SELECT` sur `measurements`, `machines` et `thresholds`.

##### Choix de conception

- **Idempotence** : `message_id` et `event_id` sont UNIQUE, et les insertions utilisent `ON CONFLICT DO NOTHING`. RabbitMQ garantit « au moins une fois » : un message peut arriver deux fois, et la base ne garde qu'une ligne.
- **Deux états distincts** : `measurements.status` est l'état déclaré par la machine (`running`, `idle`, `stopped`), `health_scores.state` est l'état de santé calculé (`OK`, `WARN`, `CRIT`, `SILENT`).
- **`received_at`** : permet de mesurer la latence de bout en bout (`received_at` moins `timestamp`) et le temps de rattrapage après une panne.
- **Pas de clé étrangère** entre les tables : une insertion n'échoue jamais parce qu'une machine est absente de `machines`, et l'ordre d'arrivée des messages n'a pas d'importance. Contrepartie : la base n'impose pas la cohérence entre les tables.

#### Storage Service

##### Présentation

Le `storage-service` (Python, `pika`, `psycopg`) archive dans PostgreSQL ce qui circule dans RabbitMQ. Il consomme deux files :

| File | Contenu | Table |
|---|---|---|
| `q.storage` | mesures publiées dans `measures.fanout` | `measurements` |
| `q.health.store` | événements de santé publiés dans `health.fanout` | `health_scores` |

##### Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `RABBITMQ_HOST`, `RABBITMQ_USER`, `RABBITMQ_PASSWORD` | Accès au broker (dans Docker : `rabbitmq`) | `localhost`, `admin`, `admin123` |
| `POSTGRES_HOST`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Accès à la base (dans Docker : `postgres`) | `localhost`, `admin`, `admin123`, `maintenance` |

Les valeurs par défaut correspondent au `.env` de développement et servent au lancement local ; dans Docker, le Compose transmet les valeurs du `.env`. Les ports (5672 et 5432), la pause de reconnexion (3 s) et le nombre de messages en cours (`prefetch` de 50) sont fixés dans le code.

##### Traitement d'un message

| Situation | Réaction du service | Résultat |
|---|---|---|
| Message valide | `INSERT ... ON CONFLICT DO NOTHING`, puis acquittement (ack) | une ligne en base |
| Message déjà reçu (même `message_id` ou `event_id`) | l'insertion ne fait rien, puis ack | pas de doublon |
| JSON illisible, champ manquant, `health_score` non numérique | nack sans remise en file | le message part dans la file morte `q.dead` |
| Valeur refusée par la base | nack sans remise en file | `q.dead` |
| PostgreSQL indisponible | nack avec remise en file, pause de 3 s, reconnexion à la base | message conservé, inséré au retour de la base |
| RabbitMQ indisponible | nouvelle tentative de connexion toutes les 3 s | reprise automatique |

##### Choix de conception

- **Acquittement manuel après l'insertion** : un message n'est confirmé à RabbitMQ qu'une fois en base. Si le service s'arrête en pleine insertion, RabbitMQ renvoie le message.
- **Une insertion et un commit par message** (mode `autocommit`) : simple, mais c'est ce qui limite le débit. Les tests de charge donnent environ 380 messages/s par instance (estimation, voir plus bas). L'insertion par lots n'est pas implémentée : c'est la première amélioration suggérée par les mesures.
- **Passage à l'échelle** : le service ne garde aucun état local. Plusieurs instances lisent la même file et se partagent les messages : `docker compose up -d --scale storage-service=3`.

##### Lancer en local, sans Docker

Il faut RabbitMQ et PostgreSQL, qui publient leurs ports sur `localhost` :

```powershell
docker compose up -d rabbitmq rabbitmq-init postgres
cd services\storage-service
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

#### Query API

##### Présentation

La `query-api` (FastAPI, port **8002**) est la seule porte du dashboard vers les données. Elle ne fait que lire PostgreSQL. Documentation interactive : <http://localhost:8002/docs>.

##### Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `POSTGRES_HOST`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Accès à la base (dans Docker : `postgres`) | `localhost`, `admin`, `admin123`, `maintenance` |

##### Routes API

| Route | Réponse |
|---|---|
| `GET /healthz` | `{"status": "ok"}` |
| `GET /machines` | une entrée par machine : `machine_id`, `type`, `status`, `state`, `health_score`, `reasons`, `window_end`, `latest` (`timestamp`, `temperature_c`, `vibration_mms`, `power_kw`, `rpm`). Une machine sans donnée renvoie `state` et `latest` à `null` |
| `GET /machines/{id}/measurements?limit=60` | dernières mesures, de la plus ancienne à la plus récente (`limit` de 1 à 1000, 60 par défaut) |
| `GET /machines/{id}/health?minutes=30` | historique `window_end`, `health_score`, `state` (`minutes` de 1 à 1440, 30 par défaut) |
| `GET /alerts?status=active` | alertes, les plus récentes d'abord (200 au plus) ; filtre `status` facultatif |

Codes d'erreur : `404` machine inconnue, `422` paramètre hors limites, `503` base indisponible.

##### Choix de conception

- **Lecture seule garantie par la base** : chaque connexion s'ouvre avec `default_transaction_read_only=on`, donc PostgreSQL refuse toute écriture, même en cas d'erreur de code.
- **`GET /machines` en une requête** : deux sous-requêtes `LATERAL` retrouvent la dernière mesure et le dernier score de chaque machine.
- **CORS ouvert** à toutes les origines, pour que le dashboard (port 8080) puisse appeler l'API (port 8002).

#### Tests unitaires (stockage et query-api)

Comme pour les autres services, ni RabbitMQ ni PostgreSQL ne sont nécessaires : la base et le canal RabbitMQ sont simulés.

```powershell
cd services\query-api
# puis services\storage-service, un service à la fois (chacun a un main.py)

.\venv\Scripts\activate

pip install -r requirements-dev.txt

python -m pytest -v
```

Résultats : [`docs/tests/pytest_query_api.txt`](docs/tests/pytest_query_api.txt) et [`docs/tests/pytest_storage.txt`](docs/tests/pytest_storage.txt).

| Service | Ce qui est vérifié |
|---|---|
| `query-api` (17 tests) | forme de la réponse de `/machines` et `null` pour une machine sans donnée, 404 sur une machine inconnue, mesures de la plus ancienne à la plus récente, limites de `limit` et `minutes` (422), filtre `status` des alertes, 503 quand la base est indisponible, CORS, connexion en lecture seule |
| `storage-service` (12 tests) | colonnes envoyées à l'insertion, `ON CONFLICT` présent dans les deux requêtes, insertion puis ack d'une mesure et d'un événement de santé, messages invalides refusés sans remise en file (`q.dead`), pas d'ack et remise en file quand la base est indisponible, reconnexion, valeur refusée par la base |

#### Tests de charge et scalabilité (Locust)

Locust envoie des lots de 10 mesures à l'ingestion (`POST /measures/batch`) pour les machines M-04 et M-05, pendant 60 s, avec 1, 2 puis 3 instances du stockage. Le simulateur est arrêté pendant les essais. La latence de bout en bout est `received_at` moins `timestamp`. Le contrôle des `seq` ne montre aucune perte ni aucun doublon dans les 7 essais.

| Instances du stockage | Cible (mes/s) | Débit réel | Bout en bout p50 | Retard max de `q.storage` | Rattrapage |
|---|---|---|---|---|---|
| 1 | 100 | 100 | 0,64 s | 35 | 5 s |
| 1 | 500 | 496 | 9,9 s | 6 874 | 18 s |
| 1 | 1000 | 668 | 34,4 s | 20 448 | 50 s |
| 2 | 500 | 495 | 0,44 s | 26 | 3 s |
| 2 | 1000 | 584 | 7,3 s | 4 826 | 12 s |
| 3 | 500 | 492 | 0,32 s | 34 | 3 s |
| 3 | 1000 | 544 | 1,4 s | 119 | 11 s |

Ce que montrent les mesures :

- **Une instance du stockage ne suffit pas à 500 mesures/s** : les messages attendent dans `q.storage` (rien n'est perdu) et la latence atteint 10 s. Deux instances suffisent à ce débit.
- **À 1000 mesures/s, chaque instance supplémentaire réduit le retard** : environ 20 000, puis 4 800, puis 119 messages en attente.
- **Le goulot suivant est l'ingestion** : la cible de 1000 mesures/s n'est jamais atteinte (544 à 668 mesures/s sur ce PC).
- **`q.monitoring` n'a jamais dépassé 34 messages en attente** : le monitoring n'est pas un goulot.

Un seul PC portable fait tourner Locust, Docker et tous les services : les valeurs absolues lui sont propres, ce sont les comparaisons qui comptent. Analyse complète, méthode et limites : [`docs/tests/ANALYSE.md`](docs/tests/ANALYSE.md). Reproduction (environ 12 minutes, environnement Python avec `locust`) :

```powershell
pip install locust
bash tests/load/run_all.sh
```

#### Limites de cette partie

- **`monitoring_ro` n'est utilisé par aucun service** : le monitoring, le stockage et la query-api se connectent avec l'utilisateur principal du `.env`. La lecture seule de la query-api repose sur l'option de session, pas sur ce rôle. Son mot de passe (`change_me`) est dans `db/init.sql` : valeur de développement.
- **Une insertion par message** : environ 380 messages/s par instance du stockage. L'insertion par lots n'est pas faite.
- **Query-api** : une connexion à la base par requête (pas de pool), pas d'authentification, CORS ouvert à toutes les origines, pas de pagination (limites fixes).
- **Tests automatisés** : les tests unitaires simulent la base. Le comportement réel de PostgreSQL (unicité, `ON CONFLICT`) est vérifié par les tests de charge (contrôle des `seq`) et par des essais manuels, pas par un test d'intégration automatisé.

---

### Partie de BEN DRIOUICHE Maryam : messagerie, monitoring et pannes

Partie de BEN DRIOUICHE Maryam : configuration de RabbitMQ, `monitoring-service`, tests de tolérance aux pannes.

---

#### 7. Messagerie RabbitMQ

##### 7.1. Topologie

Toute la configuration est dans `infra/rabbitmq/definitions.json` : exchanges, files, liaisons.

| Exchange | Type | Files liées | Rôle |
|---|---|---|---|
| `measures.fanout` | fanout | `q.storage`, `q.monitoring` | Chaque mesure acceptée est copiée vers le stockage et vers le monitoring |
| `health.fanout` | fanout | `q.alerts`, `q.health.store` | Chaque événement de santé est copié vers les alertes et vers le stockage |
| `dead.exchange` | fanout | `q.dead` | Reçoit les messages rejetés (invalides) des autres files |

```text
ingestion --> measures.fanout --+--> q.storage ----> storage-service --> PostgreSQL (measurements)
                                +--> q.monitoring -> monitoring-service
monitoring-service --> health.fanout --+--> q.alerts -------> alert-service --> table alerts
                                       +--> q.health.store -> storage-service --> PostgreSQL (health_scores)
chaque file (sauf q.dead) --rejet--> dead.exchange --> q.dead
```

##### 7.2. Garanties

| Choix | Effet |
|---|---|
| Files et exchanges **durables**, messages **persistants** (`delivery_mode=2`) | Les messages survivent à un redémarrage de RabbitMQ (volume `rabbitmq_data`) |
| **Publisher confirms** (côté ingestion) | Une mesure n'est acceptée (202) qu'après la confirmation du broker |
| **Acquittement manuel** (`ack`) après traitement | Un message n'est retiré de la file qu'une fois traité ; si le service tombe, il est redistribué |
| `x-dead-letter-exchange = dead.exchange` sur chaque file | Un message rejeté sans remise (`nack requeue=False`) va dans `q.dead` au lieu de bloquer la file |
| Livraison **at-least-once** | Un message peut arriver deux fois ; chaque consommateur est idempotent (`message_id` pour les mesures, `event_id` pour les événements de santé) |

##### 7.3. Erreurs transitoires et définitives

| Type | Exemples | Réaction |
|---|---|---|
| **Transitoire** (se corrige seule) | RabbitMQ ou PostgreSQL indisponible, nom d'hôte introuvable, connexion coupée | Pas d'ack : le message reste dans la file ; reconnexion avec attente croissante (1 s à 5 s pour le monitoring) |
| **Définitive** (le message est défectueux) | JSON invalide, champ manquant, valeur hors format | `nack` sans remise : le message part dans `q.dead` |

##### 7.4. Création automatique des files

Le service `rabbitmq-init` (image `curl`) envoie `definitions.json` à l'API de RabbitMQ (`POST /api/definitions`) une fois le broker `healthy`, puis s'arrête (`Exited (0)`). Les autres services attendent qu'il ait réussi (`service_completed_successfully`).

On n'utilise pas `management.load_definitions` dans `rabbitmq.conf` : avec cette option, RabbitMQ ne crée pas l'utilisateur par défaut et la connexion échoue (`ACCESS_REFUSED`).

Interface web : http://localhost:15672 (`RABBITMQ_USER` et `RABBITMQ_PASSWORD` du `.env`), onglet **Queues** pour voir les messages en attente et les consommateurs.

---

#### 8. Monitoring Service

##### 8.1. Présentation

Consomme les mesures de `q.monitoring`, garde une fenêtre glissante par machine, calcule un **score de santé** de 0 à 100 et un **état**, et publie un événement de santé dans `health.fanout`. C'est le seul service qui conserve un état en mémoire.

**Port des métriques (interne) :** 9102

##### 8.2. États et score

| État | Score | Condition |
|---|---|---|
| `OK` | 70 à 100 | Valeurs dans les limites et sans écart statistique |
| `WARN` | 69 au plus | Limite d'avertissement dépassée, ou écart statistique anormal |
| `CRIT` | 39 au plus | Limite critique dépassée |
| `SILENT` | 0 | Aucune mesure depuis plus de 15 s (`no_data>15s`) |

Le score est calculé sur la dernière mesure et toujours ramené dans la bande de l'état affiché.

| Détection | Principe |
|---|---|
| **Limites fixes** | Seuils par type de machine lus dans la table `thresholds` (rechargés toutes les 60 s) : pénalité de 30 (warn) ou 60 (crit) par métrique |
| **Écart statistique (z-score)** | Mesure comparée à la moyenne et à l'écart-type des 40 mesures de référence (la fenêtre de 60 mesures, sans les 20 plus récentes) ; au-delà de 3,5 écarts-types : `WARN` ; le score baisse dès 2 écarts-types |
| **Anti-rebond** | Un changement d'état n'est validé qu'après 2 mesures consécutives vers un état plus grave, et 5 vers un état moins grave |
| **Silence** | Un minuteur indépendant des messages passe la machine en `SILENT` après 15 s sans mesure ; la reprise est immédiate |
| **Machine déclarée `idle` ou `stopped`** | État `OK` avec la raison `declared_idle` ou `declared_stopped` : aucune alerte |
| **Doublons** | Une mesure déjà vue (même `message_id`) est ignorée et comptée |
| **Trous** | Un saut dans `seq` est compté (`monitoring_seq_gaps_total`) |

La référence exclut les 20 dernières mesures : une dérive lente ne doit pas entrer dans sa propre référence. Ce choix et le seuil de 3,5 viennent de l'étude de la partie 9.3.

##### 8.3. Événement publié

Un événement par machine à chaque changement d'état, et un battement toutes les 5 s :

```json
{
  "event_id": "4e7a2b90-31c5-4d8f-a6e1-0b9c7d5f2a38",
  "machine_id": "M-02",
  "window_end": "2026-11-29T14:32:05.421Z",
  "health_score": 28,
  "state": "CRIT",
  "reasons": ["temperature_crit", "temperature_zscore>3.5"],
  "samples": 60
}
```

Raisons possibles : `temperature_warn`, `temperature_crit`, `vibration_*`, `power_*`, `rpm_*` (limites fixes), `<métrique>_zscore>3.5` (écart statistique), `no_data>15s`, `declared_idle`, `declared_stopped`. Le format complet est dans `docs/contrat.md`.

##### 8.4. Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_USER`, `RABBITMQ_PASSWORD` | Accès au broker (dans Docker : `rabbitmq`) | `localhost`, `5672`, ... |
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Accès à la base (seuils, types de machines, reconstruction) | `postgres`, `5432`, ... |
| `WINDOW_SIZE` | Taille de la fenêtre glissante par machine | `60` |
| `BASELINE_SKIP_LAST` | Mesures récentes exclues de la référence | `20` |
| `MIN_BASELINE` | Mesures de référence minimales avant d'utiliser le z-score | `30` |
| `Z_WARN` | Seuil du z-score | `3.5` |
| `SIGMA_MIN_TEMP`, `SIGMA_MIN_VIB`, `SIGMA_MIN_POWER`, `SIGMA_MIN_RPM` | Plancher d'écart-type par métrique | `0.5`, `0.1`, `0.3`, `10` |
| `ESCALATE_CONFIRM`, `RECOVER_CONFIRM` | Mesures de confirmation (aggravation, retour) | `2`, `5` |
| `SILENT_TIMEOUT_SEC` | Délai sans mesure avant `SILENT` | `15` |
| `HEARTBEAT_SEC` | Période de l'événement de battement | `5` |
| `THRESHOLD_REFRESH_SEC` | Rechargement des seuils | `60` |
| `REBUILD_LOOKBACK_MIN`, `REBUILD_RETRIES` | Reconstruction des fenêtres au démarrage | `10`, `30` |
| `PREFETCH` | Messages en cours par consommateur | `100` |
| `METRICS_PORT` | Port des métriques Prometheus | `9102` |

##### 8.5. Redémarrage et reprise

- **Au démarrage**, les fenêtres sont reconstruites depuis PostgreSQL (`measurements`, dix dernières minutes) : le service reprend sans repartir de zéro. Si la base est indisponible, il démarre en mode dégradé (fenêtres vides) et le journal l'indique.
- **Si RabbitMQ tombe**, le service se reconnecte tout seul avec un délai croissant plafonné à 5 s ; pendant ce temps, les mesures s'accumulent dans `q.monitoring`.
- **Les événements non encore publiés** sont gardés en mémoire et republiés avec le même `event_id` : le stockage les dédoublonne.
- Un message invalide part dans `q.dead` sans bloquer la file.

##### 8.6. Métriques Prometheus

| Métrique | Signification |
|---|---|
| `monitoring_measures_processed_total` | Mesures traitées |
| `monitoring_measures_duplicates_total` | Doublons ignorés |
| `monitoring_measures_rejected_total` | Messages invalides envoyés en `q.dead` |
| `monitoring_seq_gaps_total` | Trous détectés dans `seq` |
| `monitoring_health_events_published_total{state}` | Événements de santé publiés, par état |
| `monitoring_pending_events` | Événements en attente de publication |
| `monitoring_health_score{machine_id}` | Dernier score de chaque machine |
| `monitoring_process_seconds` | Durée de traitement d'une mesure |

##### 8.7. Tests et fonctionnalités testées

```powershell
cd services\monitoring-service

.\venv\Scripts\activate

pip install -r requirements.txt

pytest
```

14 tests, sans RabbitMQ ni PostgreSQL (`pytest.ini` règle le chemin d'import).

| Fichier | Ce qui est vérifié |
|---|---|
| `tests/test_scoring.py` (8 tests) | Niveaux des limites fixes (dans les limites, warn, crit), valeurs normales : état `OK` et score élevé, dépassement de la limite d'avertissement puis de la limite critique, z-score qui prévient avant la limite, plancher d'écart-type contre les fausses alertes, z-score inactif avec moins de deux mesures de référence, score qui baisse quand l'écart augmente |
| `tests/test_engine.py` (6 tests) | Doublon ignoré, changement d'état validé seulement après confirmation (anti-rebond), `SILENT` après le délai puis reprise, événement publié au changement d'état, machine arrêtée sans alerte (`declared_stopped`), score publié cohérent avec la bande de l'état |

Les scénarios de panne de la partie 9 complètent ces tests unitaires : ils vérifient le comportement avec les vrais services Docker.

##### 8.8. Lancer en local, sans Docker

```powershell
cd services\monitoring-service

python -m venv venv

.\venv\Scripts\activate

pip install -r requirements.txt

. ..\..\scripts\dev_env.ps1

python main.py
```

(`dev_env.ps1` charge le `.env` et pointe RabbitMQ et PostgreSQL sur `localhost`.)

---

#### 9. Scénarios de panne

##### 9.1. Lancer les scénarios

Prérequis : `docker compose up -d` (tous les services démarrés) et le venv du monitoring (il contient `pika` et `psycopg`). À la racine du dépôt :

```powershell
. .\scripts\dev_env.ps1

.\services\monitoring-service\venv\Scripts\python.exe scripts\scenarios\run_scenarios.py 1 --runs 1
```

| Option | Effet |
|---|---|
| `1 2 3 4a 4b 5 6` | Scénarios à lancer (par défaut 1 à 5 ; le 6 est long) |
| `--runs N` | Nombre d'essais par scénario (3 pour le rapport) |
| `--minutes N`, `--label "..."` | Durée et étiquette du scénario 6 |

Le script écoute RabbitMQ avec deux files d'espionnage (copie de `measures.fanout` et de `health.fanout`) : il ne dépend ni du stockage ni de l'alert-service, et ne prend aucun message aux vrais services. Les scénarios 4 et 5 **arrêtent vraiment** des conteneurs (ils sont relancés à la fin). Les résultats sont écrits dans `docs/tests/scenarios_results.md` (écrasé à chaque lancement) : copiez-le sous un autre nom pour le conserver.

**Sans solliciter son poste** : le workflow `.github/workflows/experiences.yml` démarre toute la plateforme sur un serveur GitHub, lance les scénarios et le test de performance, puis dépose les résultats dans un artefact téléchargeable. Dans l'onglet **Actions** du dépôt : « Expériences », **Run workflow** (scénarios, nombre d'essais, débits et limite de processeur au choix). Détails dans [`docs/tests/README.md`](docs/tests/README.md).

##### 9.2. Scénarios et résultats

Chaque scénario a été lancé 3 fois en local, puis rejoué sur GitHub Actions (3 exécutions indépendantes, tous les scénarios réussis : `docs/tests/ci-run1`, `ci-run2-a`, `ci-run3-b`). Résultats détaillés dans `docs/tests/`.

| # | Scénario | Résultat mesuré |
|---|---|---|
| 1 | **Surchauffe** (`overheat`) | `WARN` en 4 à 9 s, `CRIT` en 14 à 16 s ; retour à `OK` environ 5 s après la reprise |
| 2 | **Dérive de vibration** (`vibration_drift`) | Détectée par le z-score en 19 s en moyenne, soit **25 s avant** la limite d'avertissement et **72 s avant** la limite critique (réglage final) |
| 3 | **Machine silencieuse** (`stopped`) | `SILENT` en 15 s (score 0, `no_data>15s`) ; retour à `OK` dès la première mesure (0,5 à 1 s) |
| 4a | **Arrêt du stockage** 30 s | 89 à 105 messages accumulés dans `q.storage`, rattrapage en 5 à 8 s, **0 perte** (chaque mesure publiée retrouvée en base), 0 doublon |
| 4b | **Arrêt du monitoring** 30 s | 87 à 99 messages accumulés dans `q.monitoring`, rattrapage en 2 à 8 s, 0 trou de `seq`, 0 doublon, **aucun faux `SILENT`** (fenêtres reconstruites depuis PostgreSQL ; sur GitHub Actions, environ 110 mesures reçues deux fois à la reprise, depuis la base puis depuis la file, sont ignorées grâce à `message_id`) |
| 5 | **RabbitMQ coupé** 25 s, puis message invalide | L'ingestion répond **503**, le simulateur réessaie, **0 perte** ; le message invalide arrive dans `q.dead` en 4 à 5 s sans bloquer le flux ; reconnexion du monitoring en 18 s (**43 s** avant la correction du backoff), dont 13 s de démarrage de RabbitMQ (12,6 à 13,6 s sur GitHub Actions, où RabbitMQ redémarre en 4 s) |
| 6 | **Faux positifs** (30 min sans panne) | Voir 9.3 |

Une panne du réseau et un arrêt de la machine ne se distinguent pas depuis le monitoring : les deux donnent `SILENT`.

Les diagrammes de séquence des pannes (arrêt du stockage, RabbitMQ coupé), le cas réel d'erreur transitoire classée à tort comme définitive et la liste des mécanismes qui garantissent 0 perte et 0 doublon sont dans `docs/pannes.md`.

##### 9.3. Compromis détection précoce et fausses alertes

Le z-score prévient avant la limite fixe, au prix de fausses alertes. Mesures et simulation (le vrai moteur, 16 réglages, 24 machine-heures chacun) :

| Réglage (`Z_WARN`, référence sans les N dernières mesures) | Fausses alertes par heure (3 machines) | Dérive prévenue avant la limite |
|---|---|---|
| 3,0 et 10 (réglage initial) | 4 (simulation) à 8 (mesure Docker) | 99 % |
| 3,5 et 10 | 0,25 | 69 % (la dérive contamine sa référence) |
| **3,5 et 20 (réglage retenu)** | **0,4** | **100 %** |

Coût du réglage retenu : le retour à `OK` après la fin d'une panne est plus lent (26 à 30 s au lieu de 5 à 24 s). Détails, comparaison simulation et Docker, et limites : `docs/tests/simulation_reglage.md` (script : `scripts/analysis/simulation_reglage.py`).

##### 9.4. Performance du monitoring

Le script `scripts/scenarios/perf_monitoring.py` publie des mesures directement dans `q.monitoring` à des débits croissants et relève le débit traité, le retard dans la file et le processeur utilisé. Mesures sur un serveur GitHub Actions (4 processeurs, 16 Go), une instance du monitoring :

| Débit visé (mesures/s) | Débit traité | Retard en fin de palier | Processeur du conteneur | Verdict |
|---|---|---|---|---|
| 1600 | 1600 | 0 | 40 % | tient |
| 3200 | 3200 | 0 | 76 % | tient |
| 6400 | **3505** | 53 973 messages | 89 % | **sature** |
| 9600 | **3497** | 56 550 messages | 88 % | **sature** |

- **Capacité d'une instance : environ 3 500 mesures/s** (plateau net aux deux paliers saturés). Le goulot est un seul cœur de processeur : le service est monocœur, car il garde l'état de chaque machine en mémoire.
- **Rien n'est perdu à la saturation** : le retard s'accumule dans la file durable et se résorbe en 11 à 12 s après l'arrêt de l'émission.
- **Place dans la chaîne de capacités** : ingestion REST 550 à 670 mesures/s et stockage environ 380 mesures/s (tests de charge de ELQOURCHI Abdelhadi, sur un portable), monitoring environ 3 500 mesures/s : le monitoring n'est pas le goulot. À une mesure par machine et par seconde, une instance suffit pour environ 3 500 machines.
- Les serveurs GitHub varient (le même débit de 1600 mesures/s a coûté 20 à 40 % d'un cœur selon l'exécution) : ce sont des ordres de grandeur. Analyse complète, limite de processeur à 0,25 et limites de la méthode : [`docs/tests/PERFORMANCE_MONITORING.md`](docs/tests/PERFORMANCE_MONITORING.md).

##### 9.5. Limites

- Le simulateur produit un bruit gaussien indépendant ; de vraies machines ont un bruit plus complexe.
- Une instance du monitoring suffit à l'échelle du projet (environ 3 500 mesures/s) ; au-delà, c'est elle qui limiterait le système. Les messages portent `routing_key = machine_id`, ce qui permettrait de répartir les machines entre plusieurs instances (exchange de hachage cohérent), non implémenté.
- Les mesures de fausses alertes reposent sur peu d'événements : seuls les ordres de grandeur sont fiables.
- Les mesures de performance viennent de serveurs partagés dont la vitesse varie ; le monitoring y est mesuré seul, alors qu'en situation réelle il partage la machine avec les autres services.

---

### Partie de ABEN Salma : dashboard, Docker Compose, supervision et test de bout en bout

Partie de ABEN Salma : dashboard, déploiement avec Docker Compose, Prometheus et Grafana, test de bout en bout.

#### 10. Dashboard

##### 10.1. Présentation

Page web unique, `dashboard/index.html` (HTML, JavaScript, Chart.js 4.4.1), servie par un conteneur Nginx (`nginx:alpine`). Elle ne lit jamais la base : elle appelle seulement la query-api, en lecture seule. Elle se rafraîchit toute seule toutes les 5 secondes.

Port : 8080. Adresse : http://localhost:8080

##### 10.2. Écrans

| Écran | Contenu |
|---|---|
| Machines | 4 compteurs (OK, Attention, Critique, Silencieuse) et une carte par machine : identifiant, type, état déclaré (en marche, au ralenti, arrêtée), score de santé, 4 valeurs en direct (température, vibration, consommation électrique, vitesse de rotation), raisons de l'état en français, ancienneté de la dernière mesure |
| Détail d'une machine (clic sur une carte) | 4 valeurs actuelles, 4 courbes (60 dernières mesures) et courbe du score de santé (30 dernières minutes) |
| Alertes | Tableau filtrable par machine, gravité et statut : date de création, machine, type, gravité, statut, date de résolution |
| État du système | Liens vers le tableau Grafana (http://localhost:3000/d/etat-systeme) et vers les cibles de Prometheus (http://localhost:9090/targets) |

##### 10.3. Données lues

Le dashboard appelle la query-api sur http://localhost:8002 (le port publié par Docker Compose).

| Route | Usage |
|---|---|
| `GET /machines` | Écran Machines : état, score, raisons, dernière mesure |
| `GET /machines/{id}/measurements?limit=60` | Courbes de mesures du détail |
| `GET /machines/{id}/health?minutes=30` | Courbe du score de santé |
| `GET /alerts` | Écran Alertes |

##### 10.4. Réglages

Trois constantes en haut du script de `dashboard/index.html` :

| Constante | Rôle | Défaut |
|---|---|---|
| `USE_FAKE` | `true` : données de démonstration, sans query-api | `false` |
| `API_URL` | Adresse de la query-api | `http://localhost:8002` |
| `REFRESH_MS` | Période de rafraîchissement, en millisecondes | `5000` |

##### 10.5. Choix de conception

- **Une seule page, sans outil de compilation** : un fichier HTML servi tel quel par Nginx, facile à relire et à déployer.
- **Période de 5 secondes** : c'est celle du battement du monitoring (partie 8.3) ; rafraîchir plus vite n'apporterait rien.
- **États en couleur** : OK (vert), WARN (orange, « Attention »), CRIT (rouge, « Critique »), SILENT (gris, « Silencieuse »).
- **Raisons lisibles** : les valeurs de `reasons` du contrat sont traduites en français (`temperature_crit` : « Température critique », `<métrique>_zscore` : « ... anormale (écart statistique) », `no_data>15s` : « Aucune donnée depuis plus de 15 s »). Une raison inconnue est affichée telle quelle.
- **Gravité des alertes** : la base renvoie `warning` et `critical` ; le dashboard les affiche « Attention » et « Critique » et filtre sur ces deux niveaux.
- **Panne de l'API** : un bandeau rouge signale que les données peuvent être obsolètes, la page ne plante pas.
- **Machine sans mesure ou sans score** : la query-api renvoie alors des valeurs `null` ; la machine s'affiche « Silencieuse » avec « — » à la place des valeurs.
- **Sécurité de l'affichage** : tout texte venant de l'API est inséré avec `textContent`, jamais comme du HTML, pour éviter l'injection de code.

##### 10.6. Modifier et tester en local

Le dossier `dashboard/` est monté en lecture seule dans le conteneur Nginx : après une modification de `index.html`, rechargez la page avec Ctrl+F5, sans reconstruire d'image. Pour travailler sans les autres services, mettre `USE_FAKE` à `true`.

##### 10.7. Limites

- La bibliothèque Chart.js est chargée depuis un CDN (cdnjs) : une connexion Internet est nécessaire pour afficher les courbes.
- Le rafraîchissement par interrogation régulière (pas de mise à jour poussée par le serveur).
- Pas d'authentification : le dashboard et la query-api (CORS ouvert) sont prévus pour une démonstration locale.
- Le type de machine est celui de la table `machines` (`default` pour les machines simulées).

#### 11. Docker Compose

##### 11.1. Présentation

Le fichier `docker-compose.yml`, à la racine, lance l'ensemble de la plateforme avec `docker compose up -d --build` : 12 services, dont `rabbitmq-init` qui s'arrête après avoir créé les exchanges et les files. Compose crée un réseau commun où les services se joignent par leur nom (par exemple `rabbitmq:5672`). Les identifiants viennent du fichier `.env` (variables `${...}`). Les schémas sont dans `docs/architecture.md`.

##### 11.2. Ordre de démarrage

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

##### 11.3. Healthchecks

| Service | Test | Réglage |
|---|---|---|
| `rabbitmq` | `rabbitmq-diagnostics -q ping` | toutes les 10 s, 10 essais, 20 s avant le premier |
| `postgres` | `pg_isready` sur l'utilisateur et la base du `.env` | toutes les 5 s, 10 essais |
| `ingestion-service` | requête HTTP `GET /docs` faite avec Python (l'image `python:3.12-slim` n'a pas `curl`) | toutes les 5 s, 10 essais, 10 s avant le premier |

Un service n'est déclaré `healthy` que lorsque son test réussit : Compose ne lance donc pas les services qui en dépendent avant qu'il réponde vraiment.

##### 11.4. Redémarrage et persistance

- `restart: unless-stopped` sur tous les services sauf `rabbitmq-init`, qui ne s'exécute qu'une fois (`restart: "no"`). Après l'arrêt puis le redémarrage du poste, la plateforme est repartie sans intervention.
- Deux volumes conservent les données : `rabbitmq_data` (messages et configuration) et `pgdata` (base PostgreSQL).
- Fichiers de configuration montés en lecture seule : `db/init.sql`, `infra/rabbitmq/definitions.json`, `infra/prometheus/prometheus.yml`, `infra/grafana/provisioning`, `dashboard/`.

##### 11.5. Limites

- `monitoring-service`, `storage-service`, `alert-service`, `query-api`, `machine-simulator`, `prometheus` et `grafana` n'ont pas de healthcheck (la query-api expose pourtant `/healthz`).
- Une seule instance par service : la tolérance aux pannes repose sur le redémarrage automatique et sur les files RabbitMQ, pas sur la réplication.

#### 12. Prometheus et Grafana

##### 12.1. Prometheus

Image `prom/prometheus:v2.55.1`, port 9090, configuration dans `infra/prometheus/prometheus.yml`. Il relève les métriques toutes les 5 secondes, sur trois cibles :

| Tâche (`job`) | Cible | Contenu |
|---|---|---|
| `monitoring-service` | `monitoring-service:9102/metrics` | Métriques `monitoring_*` (partie 8.6) |
| `rabbitmq` | `rabbitmq:15692/metrics` | Totaux de RabbitMQ (une seule série pour toutes les files) |
| `rabbitmq-queues` | `rabbitmq:15692/metrics/detailed` (familles `queue_coarse_metrics` et `queue_consumer_count`) | Une série par file : `rabbitmq_detailed_queue_messages_ready` et `rabbitmq_detailed_queue_consumers` |

La troisième tâche existe parce que les métriques de la deuxième ne donnent que des totaux. Vérification : http://localhost:9090/targets doit montrer les trois cibles à l'état UP.

##### 12.2. Grafana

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

##### 12.3. Limites

- L'historique de Prometheus n'est pas conservé (pas de volume) : il repart de zéro quand le conteneur est recréé.
- Grafana affiche l'état du système mais n'envoie pas d'alertes.
- Mot de passe Grafana par défaut : à changer avant tout usage autre qu'une démonstration locale.

#### 13. Test de bout en bout

##### 13.1. Présentation

`tests/e2e/e2e_surchauffe.py` vérifie qu'une panne traverse toute la chaîne : il injecte une surchauffe sur M-01 dans le simulateur, puis suit le résultat à travers le monitoring, le service d'alertes, la base et la query-api. Il n'utilise que la bibliothèque standard de Python : rien à installer.

##### 13.2. Contrôles effectués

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

##### 13.3. Lancement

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

##### 13.4. Résultats

| Exécution | Changement d'état | Alerte créée après | Retour à OK après le resume | Résultat |
|---|---|---|---|---|
| 1 | ... | ... | ... | .../7 |
| 2 | ... | ... | ... | .../7 |
| 3 | ... | ... | ... | .../7 |

Ces délais additionnent plusieurs durées : le changement d'état du monitoring (WARN en 4 à 9 s, partie 9.2), le filtre `MIN_WARN_SEC` du service d'alertes (partie 5.2), le battement de 5 s du monitoring et l'interrogation de la query-api toutes les 2 s par le test.

##### 13.5. Limites

- Un seul scénario automatisé (surchauffe) ; les autres pannes sont couvertes par `scripts/scenarios/run_scenarios.py` (partie 9) et jouées à la main.
- Le test pilote M-01 : ne pas le lancer pendant qu'un autre test utilise la même machine.
- Les délais sont mesurés depuis le poste qui lance le test, à 2 s près.

## Structure du dépôt

```
maintenance-predictive/
├── docker-compose.yml            lancement de l'ensemble des services
├── .env.example                  modèle du fichier de configuration (à copier en .env)
├── .github/workflows/experiences.yml   expériences sur GitHub Actions (scénarios de panne, performance)
├── services/                     un dossier par service, chacun avec son Dockerfile
│   ├── machine-simulator/
│   │   ├── simulator.py          machines simulées, modes de panne, API de pilotage (FastAPI)
│   │   ├── requirements.txt      dépendances Python
│   │   └── Dockerfile
│   ├── ingestion-service/
│   │   ├── main.py               routes /measures, /measures/batch, /health ; publication dans RabbitMQ
│   │   ├── models.py             validation (Pydantic) des mesures reçues
│   │   ├── requirements.txt
│   │   └── Dockerfile
│   ├── monitoring-service/
│   │   ├── main.py               point d'entrée : chargement de la référence, reconstruction, démarrage
│   │   ├── app/
│   │   │   ├── config.py         variables d'environnement et réglages (seuils, délais)
│   │   │   ├── models.py         validation des mesures reçues de q.monitoring
│   │   │   ├── window.py         fenêtre glissante par machine (triée, dédoublonnée)
│   │   │   ├── scoring.py        limites fixes, z-score, calcul du score et de l'état
│   │   │   ├── engine.py         anti-rebond, détection du silence, événements de santé
│   │   │   ├── runner.py         connexion à RabbitMQ, consommation, reconnexion, DLQ
│   │   │   ├── db.py             seuils et reconstruction des fenêtres depuis PostgreSQL
│   │   │   └── metrics.py        métriques Prometheus
│   │   ├── tests/                test_scoring.py, test_engine.py (14 tests)
│   │   ├── pytest.ini            chemin d'import pour lancer `pytest`
│   │   ├── requirements.txt
│   │   └── Dockerfile
│   ├── storage-service/
│   │   ├── main.py               consomme q.storage et q.health.store, insère dans PostgreSQL
│   │   ├── requirements.txt
│   │   └── Dockerfile
│   ├── alert-service/
│   │   ├── main.py               consomme q.alerts, crée et résout les alertes (table alerts)
│   │   ├── requirements.txt
│   │   └── Dockerfile
│   └── query-api/
│       ├── main.py               API de lecture seule (machines, mesures, santé, alertes)
│       ├── requirements.txt
│       └── Dockerfile
├── dashboard/
│   └── index.html                interface web (page unique), servie par un conteneur Nginx
├── db/
│   └── init.sql                  schéma et données de départ de PostgreSQL
├── infra/
│   ├── rabbitmq/definitions.json                     exchanges, files et liaisons
│   ├── prometheus/prometheus.yml                     cibles collectées
│   └── grafana/provisioning/                         source de données et tableau « État du système »
├── docs/
│   ├── contrat.md                formats des messages, exchanges et files
│   ├── architecture.md           schémas d'architecture et de déploiement
│   ├── pannes.md                 diagrammes de séquence des pannes, cas réel, mécanismes de 0 perte
│   └── tests/                    résultats et analyses : index (README.md), scénarios de panne, étude de réglage,
│                                 performance du monitoring (PERFORMANCE_MONITORING.md), tests de charge (ANALYSE.md)
├── scripts/
│   ├── dev_env.ps1               charge le .env et pointe RabbitMQ et PostgreSQL sur localhost
│   ├── requirements.txt          dépendances des scripts de test
│   ├── scenarios/                run_scenarios.py (scénarios de panne), perf_monitoring.py (débit du monitoring)
│   └── analysis/simulation_reglage.py    simulation du réglage de la détection
├── tests/
│   ├── e2e/e2e_surchauffe.py     test de bout en bout
│   └── load/                     tests de charge Locust (locustfile.py, run_load.py, run_all.sh)
└── tools/                        outils de développement : fake_measures.py (mesures de test envoyées
                                  directement dans RabbitMQ), dev_schema.sql (ancien schéma provisoire,
                                  remplacé par db/init.sql)
```

## Technologies

Python et FastAPI (services), RabbitMQ (messagerie asynchrone), PostgreSQL (stockage), Docker et Docker Compose (déploiement), Nginx, HTML, JavaScript et Chart.js (interface), Prometheus et Grafana (supervision), Locust (tests de charge), GitHub Actions (expériences).

## Dépannage

- **`db/init.sql` n'est pas pris en compte** (par exemple `relation "health_scores" does not exist`, ou le tableau de bord vide et `http://localhost:8002/machines` qui répond 500) : le fichier ne s'exécute qu'au premier démarrage d'une base vide. Pour repartir d'une base vide, arrêtez les services (`docker compose down`), supprimez le volume (`docker volume ls` donne son nom, qui se termine par `_pgdata`, puis `docker volume rm NOM`) et relancez.
- **`password authentication failed` après un changement du `.env`** : les identifiants sont mémorisés dans le volume au premier démarrage. Recréez le volume concerné (`_pgdata` pour PostgreSQL, `_rabbitmq_data` pour RabbitMQ).
- **RabbitMQ échoue avec `eacces` après un `down -v`** (Windows) : dans PowerShell, `docker compose down`, puis `docker run --rm -v maintenance-predictive_rabbitmq_data:/d alpine chown -R 999:999 /d`, puis `docker compose up -d`.
- **Un port est déjà utilisé** : un autre programme occupe 3000, 5432, 8000, 8001, 8002, 8080 ou 9090. Arrêtez-le ou changez le port dans `docker-compose.yml`.
- **Docker ne télécharge pas les images (`no such host`)** : problème de résolution de noms de Docker Desktop. Dans PowerShell, `wsl --shutdown`, puis redémarrez Docker Desktop.
- **Windows, `docker-credential-desktop: executable file not found`** : supprimez la ligne `credsStore` du fichier `~/.docker/config.json`. Docker Desktop peut la remettre à chaque démarrage.

## Sécurité (environnement de démonstration)

Le projet est prévu pour une exécution locale. L'ingestion exige une clé d'API (`API_KEY` du `.env`). La query-api est en lecture seule, mais son CORS est ouvert à toutes les origines et Grafana utilise un mot de passe par défaut : ces deux points sont à durcir avant tout déploiement réel.

## Équipe

| Membre | Compte GitHub | Responsabilités |
|---|---|---|
| BENTALEB Nouhaila | nouhailaben123 | Simulateur, ingestion, alertes, dépôt GitHub |
| ELQOURCHI Abdelhadi | abdelhadi5elqourchi | Base de données, stockage, query-api, tests de charge |
| BEN DRIOUICHE Maryam | BEN-Maryam | RabbitMQ, monitoring, scénarios de panne, performance du monitoring |
| ABEN Salma | oizys19 | Dashboard, Docker Compose, Prometheus et Grafana, test de bout en bout |
