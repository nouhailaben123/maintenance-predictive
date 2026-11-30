# Performance du monitoring-service (une instance)

Date : 2026-11-30 00:16 — 20 s par palier — 20 machines fictives — mesures publiées directement dans `q.monitoring`.

Condition : limite de processeur du monitoring : aucune

| Débit visé (mes/s) | Débit émis | Débit traité | Retard en fin de palier | Retard max | Résorption (s) | CPU du conteneur (%) | Temps moyen par mesure (ms) | Verdict |
|---|---|---|---|---|---|---|---|---|
| 1600 | 1600.0 | 1600.0 | 0 | 0 | 0.0 | 40.38 | 0.09 | tient |
| 3200 | 3200.0 | 3200.0 | 0 | 0 | 0.0 | 75.56 | 0.092 | tient |
| 6400 | 6202.1 | 3504.6 | 53973 | 53973 | 11.0 | 89.16 | 0.106 | sature |
| 9600 | 6322.6 | 3496.8 | 56550 | 56550 | 12.0 | 88.16 | 0.107 | sature |

**Débit soutenu par une instance : environ 3200 mesures/s** (plus haut palier qui tient).
Premier palier saturé : 6400 mesures/s (retard de 53973 messages en fin de palier).

ATTENTION : le générateur de charge n'atteint pas le débit visé aux paliers [9600] (débit émis inférieur de plus de 5 %) : ces paliers ne donnent qu'une borne basse.

Un palier « tient » si le retard en fin d'émission est inférieur à une demi-seconde de trafic. Le débit traité est estimé comme (messages émis − retard gagné) / durée, à `prefetch` messages près.
