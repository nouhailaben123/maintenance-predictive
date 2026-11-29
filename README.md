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

## Messagerie, monitoring et pannes

Partie de l'étudiante 3 : configuration de RabbitMQ, `monitoring-service`, tests de tolérance aux pannes.

---

# 7. Messagerie RabbitMQ

## 7.1. Topologie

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

## 7.2. Garanties

| Choix | Effet |
|---|---|
| Files et exchanges **durables**, messages **persistants** (`delivery_mode=2`) | Les messages survivent à un redémarrage de RabbitMQ (volume `rabbitmq_data`) |
| **Publisher confirms** (côté ingestion) | Une mesure n'est acceptée (202) qu'après la confirmation du broker |
| **Acquittement manuel** (`ack`) après traitement | Un message n'est retiré de la file qu'une fois traité ; si le service tombe, il est redistribué |
| `x-dead-letter-exchange = dead.exchange` sur chaque file | Un message rejeté sans remise (`nack requeue=False`) va dans `q.dead` au lieu de bloquer la file |
| Livraison **at-least-once** | Un message peut arriver deux fois ; chaque consommateur est idempotent (`message_id` pour les mesures, `event_id` pour les événements de santé) |

## 7.3. Erreurs transitoires et définitives

| Type | Exemples | Réaction |
|---|---|---|
| **Transitoire** (se corrige seule) | RabbitMQ ou PostgreSQL indisponible, nom d'hôte introuvable, connexion coupée | Pas d'ack : le message reste dans la file ; reconnexion avec attente croissante (1 s à 5 s pour le monitoring) |
| **Définitive** (le message est défectueux) | JSON invalide, champ manquant, valeur hors format | `nack` sans remise : le message part dans `q.dead` |

## 7.4. Création automatique des files

Le service `rabbitmq-init` (image `curl`) envoie `definitions.json` à l'API de RabbitMQ (`POST /api/definitions`) une fois le broker `healthy`, puis s'arrête (`Exited (0)`). Les autres services attendent qu'il ait réussi (`service_completed_successfully`).

On n'utilise pas `management.load_definitions` dans `rabbitmq.conf` : avec cette option, RabbitMQ ne crée pas l'utilisateur par défaut et la connexion échoue (`ACCESS_REFUSED`).

Interface web : http://localhost:15672 (`RABBITMQ_USER` et `RABBITMQ_PASSWORD` du `.env`), onglet **Queues** pour voir les messages en attente et les consommateurs.

---

# 8. Monitoring Service

## 8.1. Présentation

Consomme les mesures de `q.monitoring`, garde une fenêtre glissante par machine, calcule un **score de santé** de 0 à 100 et un **état**, et publie un événement de santé dans `health.fanout`. C'est le seul service qui conserve un état en mémoire.

**Port des métriques (interne) :** 9102

## 8.2. États et score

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

## 8.3. Événement publié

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

## 8.4. Variables d'environnement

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

## 8.5. Redémarrage et reprise

- **Au démarrage**, les fenêtres sont reconstruites depuis PostgreSQL (`measurements`, dix dernières minutes) : le service reprend sans repartir de zéro. Si la base est indisponible, il démarre en mode dégradé (fenêtres vides) et le journal l'indique.
- **Si RabbitMQ tombe**, le service se reconnecte tout seul avec un délai croissant plafonné à 5 s ; pendant ce temps, les mesures s'accumulent dans `q.monitoring`.
- **Les événements non encore publiés** sont gardés en mémoire et republiés avec le même `event_id` : le stockage les dédoublonne.
- Un message invalide part dans `q.dead` sans bloquer la file.

## 8.6. Métriques Prometheus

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

## 8.7. Tests et fonctionnalités testées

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

## 8.8. Lancer en local, sans Docker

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

# 9. Scénarios de panne

## 9.1. Lancer les scénarios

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

## 9.2. Scénarios et résultats

Chaque scénario a été lancé 3 fois. Résultats détaillés dans `docs/tests/`.

| # | Scénario | Résultat mesuré |
|---|---|---|
| 1 | **Surchauffe** (`overheat`) | `WARN` en 4 à 9 s, `CRIT` en 14 à 16 s ; retour à `OK` environ 5 s après la reprise |
| 2 | **Dérive de vibration** (`vibration_drift`) | Détectée par le z-score en 19 s en moyenne, soit **25 s avant** la limite d'avertissement et **72 s avant** la limite critique (réglage final) |
| 3 | **Machine silencieuse** (`stopped`) | `SILENT` en 15 s (score 0, `no_data>15s`) ; retour à `OK` dès la première mesure (0,5 à 1 s) |
| 4a | **Arrêt du stockage** 30 s | 89 à 105 messages accumulés dans `q.storage`, rattrapage en 5 à 8 s, **0 perte** (chaque mesure publiée retrouvée en base), 0 doublon |
| 4b | **Arrêt du monitoring** 30 s | 87 à 99 messages accumulés dans `q.monitoring`, rattrapage en 2 à 8 s, 0 trou de `seq`, 0 doublon, **aucun faux `SILENT`** (fenêtres reconstruites depuis PostgreSQL) |
| 5 | **RabbitMQ coupé** 25 s, puis message invalide | L'ingestion répond **503**, le simulateur réessaie, **0 perte** ; le message invalide arrive dans `q.dead` en 4 à 5 s sans bloquer le flux ; reconnexion du monitoring en 18 s (**43 s** avant la correction du backoff), dont 13 s de démarrage de RabbitMQ |
| 6 | **Faux positifs** (30 min sans panne) | Voir 9.3 |

Une panne du réseau et un arrêt de la machine ne se distinguent pas depuis le monitoring : les deux donnent `SILENT`.

## 9.3. Compromis détection précoce et fausses alertes

Le z-score prévient avant la limite fixe, au prix de fausses alertes. Mesures et simulation (le vrai moteur, 16 réglages, 24 machine-heures chacun) :

| Réglage (`Z_WARN`, référence sans les N dernières mesures) | Fausses alertes par heure (3 machines) | Dérive prévenue avant la limite |
|---|---|---|
| 3,0 et 10 (réglage initial) | 4 (simulation) à 8 (mesure Docker) | 99 % |
| 3,5 et 10 | 0,25 | 69 % (la dérive contamine sa référence) |
| **3,5 et 20 (réglage retenu)** | **0,4** | **100 %** |

Coût du réglage retenu : le retour à `OK` après la fin d'une panne est plus lent (26 à 30 s au lieu de 5 à 24 s). Détails, comparaison simulation et Docker, et limites : `docs/tests/simulation_reglage.md` (script : `scripts/analysis/simulation_reglage.py`).

## 9.4. Limites

- Le simulateur produit un bruit gaussien indépendant ; de vraies machines ont un bruit plus complexe.
- Une seule instance du monitoring : à fort débit, c'est le goulot. Les messages portent `routing_key = machine_id`, ce qui permettrait de répartir les machines entre plusieurs instances (exchange de hachage cohérent), non implémenté.
- Les mesures de fausses alertes reposent sur peu d'événements : seuls les ordres de grandeur sont fiables.

---

**Fin de la documentation.**