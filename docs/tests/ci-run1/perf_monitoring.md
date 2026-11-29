# Performance du monitoring-service (une instance)

Date : 2026-11-29 21:48 — 20 s par palier — 20 machines fictives — mesures publiées directement dans `q.monitoring`.

| Débit visé (mes/s) | Débit émis | Débit traité | Retard en fin de palier | Retard max | Résorption (s) | CPU du conteneur (%) | Temps moyen par mesure (ms) | Verdict |
|---|---|---|---|---|---|---|---|---|
| 50 | 50.0 | 50.0 | 0 | 0 | 0.0 | 3.24 | 0.097 | tient |
| 100 | 100.0 | 100.0 | 0 | 0 | 0.0 | 5.04 | 0.138 | tient |
| 200 | 200.0 | 200.0 | 0 | 0 | 0.0 | 4.19 | 0.077 | tient |
| 400 | 400.0 | 400.0 | 0 | 0 | 0.0 | 8.04 | 0.071 | tient |
| 800 | 800.0 | 800.0 | 0 | 0 | 0.0 | 12.69 | 0.068 | tient |
| 1600 | 1600.0 | 1600.0 | 0 | 0 | 0.0 | 28.81 | 0.067 | tient |

**Débit soutenu par une instance : environ 1600 mesures/s** (plus haut palier qui tient).

Un palier « tient » si le retard en fin d'émission est inférieur à une demi-seconde de trafic. Le débit traité est estimé comme (messages émis − retard gagné) / durée, à `prefetch` messages près.
