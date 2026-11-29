# Résultats des tests de charge

Machines de test : M-04 et M-05. Chaque ligne = un essai Locust.

- **Acceptées** : mesures confirmées (202) par l'ingestion
- **En base** : lignes retrouvées dans `measurements` ; **Trous seq / doublons** = vérification par `seq` sur la durée de l'essai (0 / 0 = aucune perte, aucun doublon ; En base peut dépasser Acceptées de quelques requêtes encore en vol à l'arrêt de Locust)
- **API** : latence HTTP par requête (p50 / p95 / p99, ms)
- **Bout en bout** : `received_at` - `timestamp` de la mesure (p50 / p95 / p99, ms)
- **File max** : longueur maximale de q.storage / q.monitoring
- **Rattrapage** : secondes entre la fin du test et la fin de l'insertion en base

| Essai | Cible (mes/s) | Acceptées | En base | Trous seq / doublons | Débit réel (mes/s) | API (ms) | Bout en bout (ms) | File max | Rattrapage (s) |
|---|---|---|---|---|---|---|---|---|---|
| storage-x1-u50 | 100 | 5990 | 5990 | 10 / 0 | 100 | 470 / 780 / 810 | 644 / 1182 / 1360 | 35 / 27 | 5 |
| storage-x1-u50 | 500 | 29750 | 29780 | 0 / 0 | 496 | 280 / 620 / 810 | 9866 / 14709 / 14880 | 6874 / 20 | 18 |
| storage-x1-u150 | 1000 | 40080 | 41300 | 0 / 0 | 668 | 2200 / 2900 / 3000 | 34440 / 47110 / 47942 | 20448 / 22 | 50 |
| storage-x2-u50 | 500 | 29710 | 29890 | 0 / 0 | 495 | 530 / 760 / 860 | 437 / 836 / 998 | 26 / 19 | 3 |
| storage-x2-u150 | 1000 | 35030 | 35940 | 0 / 0 | 584 | 2500 / 3000 / 3100 | 7259 / 10188 / 10679 | 4826 / 20 | 12 |
| storage-x3-u50 | 500 | 29500 | 29890 | 0 / 0 | 492 | 500 / 730 / 840 | 318 / 636 / 841 | 34 / 31 | 3 |
| storage-x3-u150 | 1000 | 32650 | 33860 | 0 / 0 | 544 | 2600 / 3300 / 3500 | 1442 / 2839 / 3270 | 119 / 34 | 11 |
