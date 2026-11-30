# Performance du monitoring-service : débit maximal d'une instance

Partie de BEN DRIOUICHE Maryam. Résultats bruts : `ci-run1/` (50 à 1600 mesures/s), `ci-run2-a/` (jusqu'à saturation), `ci-run3-b/` (limite de processeur de 0,25). Script : `scripts/scenarios/perf_monitoring.py`, lancé par le workflow `experiences.yml` (GitHub Actions).

## Méthode

- Le script publie des mesures valides directement dans `q.monitoring` (le monitoring est mesuré seul, sans l'ingestion ni le stockage) : 20 machines fictives, messages persistants, 20 s par palier.
- Pour chaque palier : débit émis, débit traité (messages émis moins retard gagné, divisé par la durée), retard dans la file à la fin du palier, temps de résorption, durée moyenne de traitement d'une mesure (métrique Prometheus du service), utilisation du processeur du conteneur (`docker stats`, un échantillon au milieu du palier).
- Un palier « tient » si le retard à la fin de l'émission est inférieur à une demi-seconde de trafic.
- Serveur : GitHub Actions `ubuntu-latest`, 4 processeurs, 16 Go. Le générateur de charge tourne sur le même serveur que le monitoring.

## Résultats

**Exécution A** : une instance, sans limite de processeur.

| Débit visé (mes/s) | Débit émis | Débit traité | Retard en fin de palier | Résorption (s) | CPU du conteneur (%) | Temps moyen par mesure (ms) | Verdict |
|---|---|---|---|---|---|---|---|
| 1600 | 1600 | 1600 | 0 | 0 | 40 | 0,090 | tient |
| 3200 | 3200 | 3200 | 0 | 0 | 76 | 0,092 | tient |
| 6400 | 6202 | **3505** | 53 973 | 11 | 89 | 0,106 | **sature** |
| 9600 | 6323 (générateur limité) | **3497** | 56 550 | 12 | 88 | 0,107 | **sature** |

![Débit traité et retard en fin de palier](ci-run2-a/perf_monitoring.png)

**Exécution B** : monitoring limité à 0,25 processeur (`cpus: 0.25`).

| Débit visé (mes/s) | Débit traité | Retard | CPU du conteneur (%) | Temps moyen par mesure (ms) | Verdict |
|---|---|---|---|---|---|
| 100 | 100 | 0 | 4 | 0,077 | tient |
| 200 | 200 | 0 | 5 | 0,081 | tient |
| 400 | 400 | 0 | 7 | 0,072 | tient |
| 800 | 800 | 0 | 11 | 0,060 | tient |
| 1600 | 1600 | 0 | 20 | 0,055 | tient |

**Exécution n° 1** (`ci-run1/`) : paliers de 50 à 1600 mesures/s, tous tenus, CPU de 3 % à 29 %.

## Interprétation

1. **Capacité d'une instance : environ 3 500 mesures/s** sur ce serveur. Aux deux paliers saturés (6400 et 9600 visés), le débit traité est identique à 0,2 % près (3505 et 3497 mesures/s), alors que le débit émis diffère : c'est un plateau, donc la capacité du service, pas celle du générateur. Le palier de 3200 mesures/s tient, avec 76 % d'un processeur.
2. **Le goulot est le processeur d'un seul cœur.** Le conteneur atteint 88 à 89 % d'un cœur à saturation : le service est monocœur (une boucle de consommation unique, car son état est gardé en mémoire par machine). Le processeur utilisé croît linéairement avec le débit (environ 0,025 point de pourcentage par mesure/s), ce qui place le plafond théorique d'un cœur vers 4 000 mesures/s ; le plateau observé est plus bas parce que le générateur de charge se partage le serveur.
3. **Rien n'est perdu à la saturation.** À 6400 mesures/s, 53 973 messages s'accumulent dans la file en 20 s ; ils sont tous traités après l'arrêt de l'émission, en 11 à 12 s (environ 4 900 mesures/s, sans concurrence du générateur). La file durable joue son rôle de tampon : la saturation dégrade la latence, pas l'intégrité.
4. **Le traitement métier est une part minoritaire du coût.** La durée de traitement d'une mesure (`monitoring_process_seconds`) est de 0,09 à 0,11 ms, alors que le coût total par message à saturation est d'environ 0,29 ms (1 / 3 500). Le reste (lecture JSON, validation Pydantic, acquittement, publication des événements) n'est pas mesuré séparément : c'est une hypothèse, à vérifier par un profilage.
5. **La limite à 0,25 processeur n'a pas saturé** : à 1600 mesures/s, le conteneur n'utilisait que 20 % d'un cœur, sous la limite de 25 %. Avec 0,010 point de pourcentage par mesure/s sur ce serveur, la saturation était attendue vers 2 000 mesures/s, au-dessus du dernier palier lancé. Il reste à confirmer que la capacité est proportionnelle à la part de processeur : lancer les paliers 1200, 1600, 2000, 2400 et 3200 avec `cpus` à 0,25.
6. **Variabilité du serveur.** Au même débit de 1600 mesures/s, le processeur mesuré est de 29 % (exécution 1), 40 % (A) et 20 % (B), et le temps moyen par mesure de 0,067, 0,090 et 0,055 ms : les serveurs partagés de GitHub n'ont pas tous la même vitesse. Les valeurs sont à lire comme des ordres de grandeur ; seule la structure du résultat (plateau net, aucune perte) est robuste.

## Place du monitoring dans la chaîne de capacités

| Composant (une instance) | Capacité observée | Origine |
|---|---|---|
| Ingestion REST | 550 à 670 mesures/s | tests de charge de ELQOURCHI Abdelhadi (portable) |
| Stockage PostgreSQL | environ 380 mesures/s | tests de charge de ELQOURCHI Abdelhadi (portable) |
| **Monitoring** | **environ 3 500 mesures/s** | cette étude (serveur GitHub) |

Le monitoring est de 5 à 9 fois au-dessus de l'ingestion et du stockage : il n'est pas le goulot du système, ce que confirme la file `q.monitoring` des tests de ELQOURCHI Abdelhadi (34 messages au plus). À une mesure par machine et par seconde, une instance suffit pour environ 3 500 machines ; le partitionnement par `machine_id` (plusieurs instances) n'est donc pas nécessaire à l'échelle du projet. Les mesures ne sont pas comparables en valeur absolue (autres machines), seul le classement l'est.

## Limites

- Serveur partagé et variable ; un échantillon de CPU par palier ; 20 s par palier ; une seule exécution par configuration.
- Le monitoring est mesuré seul : en situation réelle, il partage la machine avec l'ingestion, le stockage et RabbitMQ.
- Mesures normales uniquement : des mesures déclenchant des états WARN ou CRIT publient plus d'événements et pourraient coûter un peu plus.
- Débit traité estimé à partir de la file, à `prefetch` (100) messages près.

## Reproduire

Onglet **Actions** du dépôt, workflow « Expériences », **Run workflow** : laisser le champ des scénarios vide, mettre les débits voulus dans « Débits visés » (A : `1600 3200 6400 9600`) et, pour limiter le processeur, une valeur dans « Limite de processeur » (B : `0.25`). Résultats dans l'artefact `resultats-experiences`. Voir aussi `README.md` de ce dossier.
