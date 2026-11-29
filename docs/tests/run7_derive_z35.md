# Résultats des scénarios de panne

Date : 2026-11-29 15:56 — 3 essai(s) par scénario — machine de test : M-01

| Scénario | Essai | Résultat | Mesures |
|---|---|---|---|
| 2. Dérive de vibration | 1 | ✅ | {'premier_etat': 'WARN', 'raisons': ['vibration_zscore>3.5'], 'delai_detection_s': 23.5, 'limite_warn_franchie_apres_s': 47.1, 'avance_sur_limite_warn_s': 23.6, 'limite_crit_franchie_apres_s': 83.9, 'avance_sur_limite_crit_s': 60.3, 'retour_ok_s': 5.1} |
| 2. Dérive de vibration | 2 | ❌ | {'premier_etat': 'WARN', 'raisons': ['vibration_warn'], 'delai_detection_s': 63.0, 'limite_warn_franchie_apres_s': 56.5, 'avance_sur_limite_warn_s': -6.6, 'limite_crit_franchie_apres_s': 94.5, 'avance_sur_limite_crit_s': 31.5, 'retour_ok_s': 15.2} |
| 2. Dérive de vibration | 3 | ✅ | {'premier_etat': 'WARN', 'raisons': ['vibration_zscore>3.5'], 'delai_detection_s': 36.8, 'limite_warn_franchie_apres_s': 45.1, 'avance_sur_limite_warn_s': 8.3, 'limite_crit_franchie_apres_s': 87.2, 'avance_sur_limite_crit_s': 50.4, 'retour_ok_s': 16.5} |

## Moyennes sur les essais

- **2. Dérive de vibration** : avance_sur_limite_crit_s = moy 47.4 (min 31.5, max 60.3), avance_sur_limite_warn_s = moy 8.4 (min -6.6, max 23.6), delai_detection_s = moy 41.1 (min 23.5, max 63.0), limite_crit_franchie_apres_s = moy 88.5 (min 83.9, max 94.5), limite_warn_franchie_apres_s = moy 49.6 (min 45.1, max 56.5), retour_ok_s = moy 12.3 (min 5.1, max 16.5)
