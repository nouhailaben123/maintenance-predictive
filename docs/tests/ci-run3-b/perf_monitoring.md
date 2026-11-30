# Performance du monitoring-service (une instance)

Date : 2026-11-30 00:30 — 20 s par palier — 20 machines fictives — mesures publiées directement dans `q.monitoring`.

Condition : limite de processeur du monitoring : 0.25

| Débit visé (mes/s) | Débit émis | Débit traité | Retard en fin de palier | Retard max | Résorption (s) | CPU du conteneur (%) | Temps moyen par mesure (ms) | Verdict |
|---|---|---|---|---|---|---|---|---|
| 100 | 100.0 | 100.0 | 0 | 0 | 0.0 | 3.95 | 0.077 | tient |
| 200 | 200.0 | 200.0 | 0 | 0 | 0.0 | 5.32 | 0.081 | tient |
| 400 | 400.0 | 400.0 | 0 | 0 | 0.0 | 7.46 | 0.072 | tient |
| 800 | 800.0 | 800.0 | 0 | 0 | 0.0 | 10.57 | 0.06 | tient |
| 1600 | 1600.0 | 1600.0 | 0 | 0 | 0.0 | 19.93 | 0.055 | tient |

**Aucun palier n'a saturé le monitoring : il soutient au moins 1600 mesures/s.** C'est une borne basse, pas sa capacité maximale : relancer avec des débits plus élevés ou une limite de processeur.

Un palier « tient » si le retard en fin d'émission est inférieur à une demi-seconde de trafic. Le débit traité est estimé comme (messages émis − retard gagné) / durée, à `prefetch` messages près.
