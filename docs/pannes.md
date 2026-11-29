# Tolérance aux pannes : diagrammes et cas réel

Partie de l'étudiante 3. Les schémas sont écrits en Mermaid : GitHub les dessine directement sur cette page (pour le rapport, faire une capture d'écran de chaque schéma). Les résultats chiffrés sont dans `docs/tests/` et résumés dans la partie 9 du README.

## 1. Arrêt du stockage (scénario 4a)

Le `storage-service` est arrêté 30 s. Rien n'est perdu : RabbitMQ garde les messages dans `q.storage` (persistants, la file est durable), et le monitoring continue de fonctionner normalement.

```mermaid
sequenceDiagram
  participant S as machine-simulator
  participant I as ingestion-service
  participant R as RabbitMQ (q.storage)
  participant T as storage-service
  participant P as PostgreSQL

  Note over S,P: Fonctionnement normal
  S->>I: POST /measures (message_id, seq)
  I->>R: publication persistante
  R-->>I: confirmation du broker
  I-->>S: 202 accepté
  R->>T: livraison
  T->>P: INSERT ... ON CONFLICT (message_id) DO NOTHING
  T-->>R: ack (après l'insertion)

  Note over T: Panne : le storage-service est arrêté 30 s
  loop pendant la panne
    S->>I: POST /measures
    I->>R: publication persistante
    R-->>I: confirmation
    I-->>S: 202 accepté
    Note over R: les messages s'accumulent dans q.storage (environ 95)
  end
  Note over R: le monitoring continue : q.monitoring est consommée normalement

  Note over T: Reprise : le service redémarre
  T->>R: connexion et consommation de q.storage
  loop arriéré
    R->>T: livraison (prefetch 50)
    T->>P: INSERT ... ON CONFLICT DO NOTHING
    T-->>R: ack
  end
  Note over T,P: un message livré deux fois (non acquitté avant la panne) est ignoré par ON CONFLICT : 0 perte, 0 doublon
```

Mesures : 89 à 105 messages accumulés, rattrapage en 5 à 8 s, chaque mesure publiée retrouvée en base (138/138, 143/143, 135/135).

## 2. RabbitMQ coupé (scénario 5)

L'ingestion répond 503 tant que le broker est indisponible. Le simulateur renvoie **la même mesure** (même `message_id`, même `seq`) avec une attente croissante : il n'y a donc ni trou ni doublon. Le monitoring se reconnecte tout seul.

```mermaid
sequenceDiagram
  participant S as machine-simulator
  participant I as ingestion-service
  participant R as RabbitMQ
  participant M as monitoring-service

  Note over R: Panne : RabbitMQ arrêté 25 s
  S->>I: POST /measures (message_id=X, seq=n)
  I-xR: publication impossible
  I-->>S: 503
  loop attente croissante de 0,5 s à 10 s
    S->>I: même mesure (message_id=X, seq=n)
    I-->>S: 503
  end
  M-xR: connexion perdue
  loop reconnexion (attente de 1 s à 5 s)
    M->>R: tentative
  end

  Note over R: RabbitMQ redémarre (environ 13 s)
  S->>I: même mesure (message_id=X, seq=n)
  I->>R: publication persistante
  R-->>I: confirmation
  I-->>S: 202 accepté
  M->>R: reconnexion et consommation de q.monitoring
  Note over S,M: aucune mesure acceptée puis perdue : 0 trou de seq
```

Mesures : reconnexion du monitoring en 18 s (43 s avant le plafonnement du délai de reconnexion à 5 s), dont environ 13 s de démarrage de RabbitMQ ; message invalide arrivé dans `q.dead` en 4 à 5 s ; 0 perte.

## 3. Erreur transitoire ou définitive : un cas réel

| Type | Exemples | Réaction attendue |
|---|---|---|
| Transitoire (se corrige seule) | RabbitMQ ou PostgreSQL indisponible, **table manquante**, connexion coupée | Ne pas acquitter : le message reste dans la file |
| Définitive (le message est défectueux) | JSON invalide, champ manquant, valeur hors format | `nack` sans remise : le message part dans `q.dead` |

**Cas réel observé.** Sur un poste dont le volume PostgreSQL datait d'avant `db/init.sql`, la table `health_scores` n'existait pas. Le consommateur de `q.health.store` rangeait toute erreur SQL « autre que connexion perdue » dans la catégorie des messages défectueux : plus de 10 000 événements de santé **valides** ont fini dans `q.dead`, au lieu d'attendre dans la file que la table existe. Une table manquante est une erreur d'infrastructure, donc transitoire. Les messages restent récupérables (ils sont dans `q.dead`), mais la file de rejet ne doit contenir que de vrais messages invalides : sinon elle masque l'incident et le dashboard n'affiche rien.

**Leçon.** Classer les erreurs avant de décider quoi faire du message : une erreur du message se traite par `q.dead`, une erreur de l'environnement par une nouvelle tentative.

## 4. Pourquoi 0 perte et 0 doublon

| Mécanisme | Où | Effet |
|---|---|---|
| Publication persistante et confirmations du broker | ingestion-service | Une mesure n'est acceptée (202) qu'une fois confirmée par RabbitMQ |
| Files durables | RabbitMQ | Les messages survivent à un redémarrage du broker |
| Acquittement manuel après traitement | storage, monitoring, alert-service | Un message non acquitté est redistribué si le consommateur tombe |
| Même `message_id` et même `seq` à chaque renvoi | machine-simulator | Un renvoi n'ajoute ni trou ni mesure différente |
| `ON CONFLICT (message_id) DO NOTHING`, dédoublonnage par `message_id` et `event_id` | storage, monitoring | Une livraison en double est sans effet (idempotence) |

La livraison est **at-least-once** : un message peut arriver deux fois, jamais zéro. L'idempotence des consommateurs transforme cette garantie en effet « exactement une fois » sur les données stockées.
