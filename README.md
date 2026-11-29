# Maintenance Predictive

## Entrée des données et alertes

Partie de l'étudiant 1 : `machine-simulator`, `ingestion-service` et `alert-service`.

---

## 1. Architecture du système

```text
machine-simulator --REST--> ingestion-service --AMQP--> measures.fanout --> (stockage, monitoring)

                  (monitoring) --> health.fanout --> q.alerts --> alert-service --> table alerts
```

Le format des messages est fixé dans `docs/contrat.md`. Le lancement de l'ensemble de la plateforme est décrit dans le README racine. Les scénarios de panne sont décrits dans la partie de l'étudiante 3.

---

## 2. Lancement des services avec Docker

### 2.1. Configuration et démarrage

```powershell
copy .env.example .env

docker compose up -d --build rabbitmq rabbitmq-init postgres ingestion-service machine-simulator alert-service

docker compose ps
```

RabbitMQ et PostgreSQL doivent être `healthy` et `rabbitmq-init` doit afficher `Exited (0)`.

### 2.2. Consulter les journaux

Pour voir les journaux des services :

```powershell
docker compose logs -f machine-simulator

docker compose logs -f alert-service
```

### 2.3. Variables d'environnement

Les variables lues depuis le fichier `.env` sont :

- `RABBITMQ_USER`
- `RABBITMQ_PASSWORD`
- `POSTGRES_USER`
- `POSTGRES_PASSWORD`
- `POSTGRES_DB`
- `API_KEY`

---

# 3. Machine Simulator

## 3.1. Présentation

Le `machine-simulator` simule des machines industrielles (M-01, M-02, M-03 par défaut).

Chaque machine tourne dans son propre thread, avec son compteur `seq`, et envoie une mesure par seconde à l'ingestion.

L'état de chaque machine se pilote par une petite API.

**Port :** 8001

**Documentation interactive :** http://localhost:8001/docs

## 3.2. Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `INGESTION_URL` | Adresse de l'ingestion (dans Docker : `http://ingestion-service:8000`) | `http://localhost:8000` |
| `API_KEY` | Clé envoyée dans l'en-tête `X-API-Key` | `dev-key` |
| `MACHINES` | Liste des machines, séparées par des virgules | `M-01,M-02,M-03` |
| `INTERVAL_S` | Secondes entre deux mesures d'une machine | `1.0` |

## 3.3. API de pilotage

| Méthode | Route | Effet |
|---|---|---|
| GET | `/machines` | Mode et dernier seq de chaque machine |
| POST | `/machines/{id}/mode/{mode}` | Change le mode d'une machine (404 si machine inconnue, 400 si mode invalide) |
| POST | `/machines/{id}/resume` | Retour au mode normal |

## 3.4. Modes de simulation

| Mode | Comportement |
|---|---|
| `normal` | Valeurs gaussiennes autour de 70 °C, 3,5 mm/s, 22 kW, 2980 tr/min |
| `idle` | Machine déclarée en veille (`status=idle`), puissance basse, 0 tr/min |
| `overheat` | La température monte de 1,5 °C par mesure, jusqu'à +45 °C : franchit la limite warn puis crit |
| `vibration_drift` | La vibration monte de 0,05 mm/s par mesure (dérive lente) |
| `stopped` | La machine cesse d'émettre |
| `sensor_cut` | Le capteur est coupé : la machine cesse d'émettre |

Relancer un mode sur une machine déjà dans ce mode remet sa progression à zéro.

## 3.5. Exemples d'utilisation de l'API

```powershell
curl.exe localhost:8001/machines

curl.exe -X POST localhost:8001/machines/M-02/mode/overheat

curl.exe -X POST localhost:8001/machines/M-02/resume
```

## 3.6. Fiabilité du côté client

- `message_id` (UUID) est généré par le simulateur, jamais par l'ingestion.
- Après une erreur réseau ou une réponse 5xx, la même mesure (même `message_id`, même `seq`) est renvoyée avec un backoff exponentiel de 0,5 s à 10 s. Il n'y a donc ni trou dans les seq ni doublon à cause d'une panne.
- Une réponse 4xx (clé invalide, format refusé) n'est pas renvoyée.
- Pendant un arrêt (`stopped`, `sensor_cut`), `seq` n'avance pas : il n'y a pas de trou artificiel après la reprise.

## 3.7. Lancer en local, sans Docker

```powershell
cd services\machine-simulator

python -m venv venv

.\venv\Scripts\activate

pip install -r requirements.txt

uvicorn simulator:app --port 8001
```

---

# 4. Ingestion Service

## 4.1. Présentation

Porte d'entrée du système. Valide les mesures reçues en REST, les publie dans l'exchange `measures.fanout` de RabbitMQ et ne répond « accepté » qu'après la confirmation du broker.

**Port :** 8000

**Documentation interactive :** http://localhost:8000/docs

## 4.2. Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `RABBITMQ_URL` | Adresse du broker (dans Docker : `amqp://user:mdp@rabbitmq:5672/`) | `amqp://admin:admin123@localhost:5672/` |
| `API_KEY` | Clé attendue dans l'en-tête `X-API-Key` | `dev-key` |

**Important :** dans Docker, l'hôte est `rabbitmq` (nom du service), jamais `localhost`.

## 4.3. Routes API

| Méthode | Route | Rôle | Réponses |
|---|---|---|---|
| POST | `/measures` | Envoyer une mesure | 202, 401, 422, 503 |
| POST | `/measures/batch` | Envoyer de 1 à 500 mesures (`{"measures": [...]}`) | Mêmes codes |
| GET | `/health` | État du service | 200 |

### Signification des codes HTTP

| Code | Signification |
|---|---|
| 202 | Mesure publiée et confirmée par RabbitMQ |
| 401 | Clé d'API absente ou invalide |
| 422 | Format invalide (champ manquant, statut inconnu, seq négatif, timestamp sans fuseau) |
| 503 | RabbitMQ indisponible : le client doit réessayer |

## 4.4. Exemple d'envoi d'une mesure

Créer un fichier `m.json` :

```powershell
@'
{"message_id":"b1c9e0f2-7a4d-4c1e-9b3a-5d2f8e6a1c07","machine_id":"M-07","seq":1,
 "timestamp":"2026-11-20T10:15:00Z","status":"running",
 "values":{"temperature_c":71.4,"vibration_mms":3.8,"power_kw":22.6,"rpm":2980}}
'@ | Out-File -Encoding ascii m.json
```

Envoyer la mesure :

```powershell
curl.exe -i -X POST localhost:8000/measures -H "X-API-Key: dev-key" -H "Content-Type: application/json" --data-binary "@m.json"
```

## 4.5. Choix de conception

- **Publisher confirms :** le canal est ouvert avec `publisher_confirms=True`. Le 202 n'est renvoyé qu'après la confirmation, donc aucune mesure n'est acceptée puis perdue.
- **Timeouts :** 3 s pour la connexion et 5 s par publication, afin de toujours répondre 503 plutôt que de rester bloqué. Après une erreur, la connexion est réinitialisée et recréée à la requête suivante.
- **Démarrage tolérant :** le service démarre même si RabbitMQ est arrêté, et se connecte à la première requête.
- **Validation Pydantic :** timestamp doit contenir un fuseau (`AwareDatetime`). Une mesure invalide est refusée en 422 et n'entre jamais dans RabbitMQ.
- **Messages persistants :** `delivery_mode=2`, `message_id` repris sans modification.
- **Clé d'API :** comparée en temps constant (`secrets.compare_digest`).
- **Routing key :** `routing_key = machine_id` : sans effet sur un exchange fanout, prépare un éventuel partitionnement par machine.
- Si un lot échoue en cours de route, le client renvoie tout le lot avec les mêmes `message_id` ; le stockage absorbe les doublons par `ON CONFLICT DO NOTHING`.

## 4.6. Lancer en local, sans Docker

```powershell
cd services\ingestion-service

python -m venv venv

.\venv\Scripts\activate

pip install -r requirements.txt

uvicorn main:app --port 8000
```

---

# 5. Alert Service

## 5.1. Présentation

Consomme les événements de santé de la file `q.alerts` (publiés par le monitoring) et gère la table `alerts` de PostgreSQL.

La notification est simulée par un message dans les journaux.

Le monitoring publie un événement par machine toutes les 5 secondes, donc le même état arrive répété. Le service n'alerte qu'au changement d'état.

## 5.2. Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `RABBITMQ_URL` | Adresse du broker | `amqp://admin:admin123@localhost:5672/` |
| `POSTGRES_HOST`, `POSTGRES_PORT` | Serveur PostgreSQL | `localhost`, `5432` |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Accès à la base | `admin`, `admin123`, `maintenance` |
| `COOLDOWN_SEC` | Une alerte résolue depuis moins de N secondes est rouverte au lieu d'en créer une autre | `30` |
| `MIN_WARN_SEC` | Durée minimale d'un WARN avant d'ouvrir une alerte (filtre les pics isolés) | `8` |

## 5.3. Règles de décision

| Événement reçu | Action |
|---|---|
| Même état que le précédent (battement) | Ignoré |
| WARN ou CRIT | Ouvre une alerte active, ou change sa sévérité si elle existe déjà |
| WARN qui dure moins de `MIN_WARN_SEC` secondes | Aucune alerte |
| WARN sans raison (`reasons` vide) | Aucune alerte (suite d'un incident) |
| CRIT ou SILENT | Alerte immédiate, sans filtre de durée |
| SILENT | Ouvre une alerte de type `no_data` |
| OK | Résout toutes les alertes actives de la machine |
| Reprise après SILENT | Résout l'alerte `no_data` |
| Alerte résolue depuis moins de `COOLDOWN_SEC` secondes | Rouverte, sans nouvelle notification |

Le type d'alerte est déduit du préfixe de `reasons[0]` (`temperature_crit` donne `temperature`, `vibration_zscore>3` donne `vibration`, `no_data>15s` donne `no_data`).

Une machine qui reçoit un état `declared_idle` ou `declared_stopped` n'est pas en alerte (état OK côté monitoring).

## 5.4. Table alerts

| Colonne | Contenu |
|---|---|
| `machine_id` | Machine concernée |
| `type` | temperature, vibration, power, rpm, no_data |
| `severity` | warning ou critical |
| `status` | active ou resolved |
| `last_event_id` | Dernier événement de santé ayant modifié l'alerte |
| `created_at`, `resolved_at` | Ouverture et résolution |

Un index unique partiel sur `(machine_id, type) WHERE status = 'active'` garantit une seule alerte active par machine et par type, même avec plusieurs instances du service.

(Adapter `-U` et `-d` à votre `.env`.)
## 5.8. Lancer en local, sans Docker

```powershell
cd services\alert-service

python -m venv venv

.\venv\Scripts\activate

pip install -r requirements.txt

python main.py
```

---

# 6. Tests

Les tests pytest ne nécessitent ni RabbitMQ ni PostgreSQL : le broker et la base sont simulés.

## 6.1. Exécution des tests

```powershell
cd services\ingestion-service
# puis services\alert-service

.\venv\Scripts\activate

pip install -r requirements.txt pytest httpx

python -m pytest -v
```

## 6.2. Fonctionnalités testées

| Service | Ce qui est vérifié |
|---|---|
| `ingestion-service` | 401 sans clé ou avec une mauvaise clé, 202 avec routing_key, message_id conservé et mode persistant, 422 sur un timestamp sans fuseau, un statut inconnu, un seq négatif, un UUID invalide ou un lot vide, 503 quand le broker est indisponible |
| `alert-service` | Type d'alerte déduit des raisons, rejet des événements invalides, création d'une alerte sur WARN, battements répétés ignorés (aucun accès à la base), résolution sur OK, alerte no_data sur SILENT, filtre MIN_WARN_SEC, indépendance des machines |

---

**Fin de la documentation.**