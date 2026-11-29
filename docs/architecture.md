# Architecture et déploiement

Les schémas ci-dessous sont écrits en Mermaid : GitHub les dessine directement sur cette page. Pour le rapport, faites une capture d'écran de chaque schéma depuis GitHub.

## 1. Architecture logique

```mermaid
flowchart LR
  subgraph DONNEES["Chaîne de données"]
    SIM["machine-simulator"] -->|REST| ING["ingestion-service"]
    ING -->|AMQP| MF(("measures.fanout"))
    MF --> QS["q.storage"] --> STO["storage-service"]
    MF --> QM["q.monitoring"] --> MON["monitoring-service"]
    MON --> HF(("health.fanout"))
    HF --> QA["q.alerts"] --> ALE["alert-service"]
    HF --> QH["q.health.store"] --> STO
    STO --> PG[("PostgreSQL")]
    ALE --> PG
  end
  PG --> API["query-api"]
  API -->|REST| DASH["dashboard"]
  MON -. métriques .-> PROM["Prometheus"]
  RMQ["RabbitMQ"] -. métriques .-> PROM
  PROM --> GRAF["Grafana"]
```

Les deux ronds `measures.fanout` et `health.fanout` sont des exchanges RabbitMQ de type fanout : chaque message est copié dans toutes les files liées. Les formats de messages sont dans `docs/contrat.md`.

## 2. Diagramme de déploiement

```mermaid
flowchart TB
  subgraph HOTE["Machine hôte : Docker Desktop et Docker Compose"]
    subgraph NET["Réseau Docker : maintenance-predictive_default"]
      subgraph APP["Services applicatifs (images construites localement, base python:3.12-slim)"]
        SIM["machine-simulator : port 8001"]
        ING["ingestion-service : port 8000"]
        MON["monitoring-service : port 9102 interne"]
        STO["storage-service"]
        ALE["alert-service"]
        API["query-api : port 8002"]
      end
      subgraph INFRA["Infrastructure"]
        RMQ["rabbitmq 3-management : ports 5672 et 15672"]
        INIT["rabbitmq-init : terminé après la création des files"]
        PG["postgres 16 : port 5432"]
      end
      subgraph FRONT["Interface et supervision"]
        DASH["dashboard nginx:alpine : port 8080"]
        PROM["prometheus v2.55.1 : port 9090"]
        GRAF["grafana 11.3.0 : port 3000"]
      end
    end
    V1[("volume rabbitmq_data")]
    V2[("volume pgdata")]
  end
  RMQ --- V1
  PG --- V2
```

Les ports affichés sont ceux publiés sur la machine hôte. Les services communiquent entre eux par leur nom sur le réseau Docker (par exemple `rabbitmq:5672`).

## 3. Ordre de démarrage

| Service | Attend | Condition |
|---|---|---|
| `rabbitmq-init` | `rabbitmq` | `service_healthy` |
| `ingestion-service` | `rabbitmq`, `rabbitmq-init` | `service_healthy`, `service_completed_successfully` |
| `monitoring-service`, `storage-service`, `alert-service` | `rabbitmq`, `rabbitmq-init`, `postgres` | `service_healthy`, `service_completed_successfully`, `service_healthy` |
| `query-api` | `postgres` | `service_healthy` |
| `machine-simulator` | `ingestion-service` | démarré (`service_started`) |
| `prometheus` | `rabbitmq` | `service_healthy` |
| `grafana` | `prometheus` | démarré |

Tous les services redémarrent automatiquement (`restart: unless-stopped`), sauf `rabbitmq-init` qui ne s'exécute qu'une fois.

## 4. Scénario du test de bout en bout

```mermaid
sequenceDiagram
  participant T as Test e2e
  participant S as machine-simulator
  participant M as monitoring-service
  participant A as alert-service
  participant Q as query-api
  T->>S: POST /machines/M-01/mode/overheat
  S->>M: mesures en surchauffe (via ingestion et RabbitMQ)
  M->>A: événement de santé WARN ou CRIT
  A->>A: crée l'alerte dans PostgreSQL
  T->>Q: GET /machines et GET /alerts (toutes les 2 s)
  Q-->>T: état WARN ou CRIT, alerte active
  T->>S: POST /machines/M-01/resume
  T->>Q: GET /machines et GET /alerts
  Q-->>T: état OK, alerte résolue
```
