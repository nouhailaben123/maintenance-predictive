# Tests de charge et de scalabilité : analyse

Partie de l'étudiant 2. Scripts : `tests/load/` (campagne complète : `bash tests/load/run_all.sh`, environ 12 minutes). Résultats bruts : `docs/tests/RESULTATS.md` et `docs/tests/results/` (CSV de Locust et longueur des files toutes les 2 s).

## Méthode

- Locust envoie des lots de 10 mesures (`POST /measures/batch`) pour les machines M-04 et M-05, sans lien avec le simulateur, arrêté pendant les essais.
- Chaque essai dure 60 s. Débits cibles : 100, 500 et 1000 mesures/s, avec 1, 2 puis 3 instances du `storage-service` (`docker compose up --scale`).
- 100 et 500 mes/s : 50 utilisateurs virtuels. 1000 mes/s : 150 utilisateurs virtuels (essai de saturation).
- Latence de bout en bout : `received_at` (insertion en base) moins `timestamp` de la mesure. Elle inclut le temps passé dans l'API d'ingestion.
- Perte et doublons : contrôle des `seq` par machine sur la durée de l'essai. L'unicité de `message_id` interdit de toute façon un doublon en base.
- Rattrapage : temps entre la fin du test et la fin de l'insertion de la file `q.storage`.
- Un seul PC portable fait tourner Locust, Docker et tous les services : les valeurs absolues sont propres à cette machine, ce sont les comparaisons qui comptent.

## Résultats

| Instances storage | Cible (mes/s) | Débit réel | API p50 / p95 / p99 (ms) | Bout en bout p50 / p95 / p99 (s) | `q.storage` max | Rattrapage (s) |
|---|---|---|---|---|---|---|
| 1 | 100 | 100 | 470 / 780 / 810 | 0,64 / 1,18 / 1,36 | 35 | 5 |
| 1 | 500 | 496 | 280 / 620 / 810 | 9,9 / 14,7 / 14,9 | 6 874 | 18 |
| 1 | 1000 | 668 | 2200 / 2900 / 3000 | 34,4 / 47,1 / 47,9 | 20 448 | 50 |
| 2 | 500 | 495 | 530 / 760 / 860 | 0,44 / 0,84 / 1,00 | 26 | 3 |
| 2 | 1000 | 584 | 2500 / 3000 / 3100 | 7,3 / 10,2 / 10,7 | 4 826 | 12 |
| 3 | 500 | 492 | 500 / 730 / 840 | 0,32 / 0,64 / 0,84 | 34 | 3 |
| 3 | 1000 | 544 | 2600 / 3300 / 3500 | 1,4 / 2,8 / 3,3 | 119 | 11 |

## Ce que montrent les mesures

1. **Aucune perte, aucun doublon.** Dans les 7 essais, la base contient au moins autant de lignes que de mesures confirmées (202). L'écart (au plus 1 220) correspond aux requêtes encore en cours quand Locust s'arrête (au plus utilisateurs x 10). Le seul trou de `seq` (10 numéros, premier essai) vient d'une requête échouée côté client et jamais confirmée.
2. **Une instance du storage ne suffit pas à 500 mes/s.** Elle traite environ 380 messages/s (estimation : à 500 mes/s, 6 874 messages s'accumulent en 60 s et la file se vide en 18 s). Les messages attendent dans `q.storage` : rien n'est perdu, mais la latence de bout en bout atteint 10 à 15 s.
3. **Le passage à l'échelle fonctionne.** À 500 mes/s, deux instances suffisent (p50 de 9,9 s à 0,44 s). À 1000 mes/s, chaque instance supplémentaire réduit le retard : 20 448, puis 4 826, puis 119 messages en attente. Sur trois campagnes, le retard maximal était de 18 417 à 20 673 (1 instance), 3 532 à 4 826 (2) et 102 à 339 (3).
4. **Le goulot suivant est l'ingestion.** La cible de 1000 mes/s n'est jamais atteinte : 544 à 668 mes/s. Piste : l'ingestion publie les messages d'un lot un par un en attendant la confirmation de chacun ; les publier en parallèle devrait augmenter le débit (à vérifier).
5. **Le débit réel baisse quand on ajoute des instances** (668, 584, 544), dans les trois campagnes. Hypothèse non vérifiée : les conteneurs se partagent le processeur du portable.
6. **La latence de l'API dépend du nombre de clients simultanés.** À 100 mes/s, elle est de 0,5 à 0,7 s avec 50 utilisateurs et de 1,7 à 2,1 s avec 150.
7. **Le monitoring n'est pas un goulot** : `q.monitoring` n'a jamais dépassé 34 messages en attente.

## Limites

- Une seule machine, essais de 60 s, trois campagnes complètes.
- Une requête a échoué (`HTTP 0`) au début du premier essai de chaque campagne, sans cause identifiée.
- Le nombre de mesures confirmées vient du CSV de Locust, écrit périodiquement : pour 3 essais il était en retard sur le résumé final. Les valeurs de ce document sont celles du résumé final de Locust.

## Pistes d'amélioration

- Insertion par lots dans le `storage-service` (un seul INSERT pour plusieurs messages) : c'est la limite à 500 mes/s avec une instance.
- Publication concurrente des messages d'un lot dans l'ingestion.
