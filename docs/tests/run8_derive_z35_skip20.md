# Résultats des scénarios de panne

Date : 2026-11-29 16:45 — 3 essai(s) par scénario — machine de test : M-01

| Scénario | Essai | Résultat | Mesures |
|---|---|---|---|
| 2. Dérive de vibration | 1 | ✅ | {'premier_etat': 'WARN', 'raisons': ['vibration_zscore>3.5'], 'delai_detection_s': 23.4, 'limite_warn_franchie_apres_s': 44.5, 'avance_sur_limite_warn_s': 21.1, 'limite_crit_franchie_apres_s': 88.5, 'avance_sur_limite_crit_s': 65.1, 'retour_ok_s': 26.5} |
| 2. Dérive de vibration | 2 | ✅ | {'premier_etat': 'WARN', 'raisons': ['vibration_zscore>3.5'], 'delai_detection_s': 15.3, 'limite_warn_franchie_apres_s': 48.0, 'avance_sur_limite_warn_s': 32.7, 'limite_crit_franchie_apres_s': 90.9, 'avance_sur_limite_crit_s': 75.6, 'retour_ok_s': 27.0} |
| 2. Dérive de vibration | 3 | ✅ | {'premier_etat': 'WARN', 'raisons': ['vibration_zscore>3.5'], 'delai_detection_s': 18.9, 'limite_warn_franchie_apres_s': 40.2, 'avance_sur_limite_warn_s': 21.4, 'limite_crit_franchie_apres_s': 92.9, 'avance_sur_limite_crit_s': 74.0, 'retour_ok_s': 29.5} |

## Moyennes sur les essais

- **2. Dérive de vibration** : avance_sur_limite_crit_s = moy 71.6 (min 65.1, max 75.6), avance_sur_limite_warn_s = moy 25.1 (min 21.1, max 32.7), delai_detection_s = moy 19.2 (min 15.3, max 23.4), limite_crit_franchie_apres_s = moy 90.8 (min 88.5, max 92.9), limite_warn_franchie_apres_s = moy 44.2 (min 40.2, max 48.0), retour_ok_s = moy 27.7 (min 26.5, max 29.5)
