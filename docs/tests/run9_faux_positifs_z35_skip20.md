# Résultats des scénarios de panne

Date : 2026-11-29 17:19 — 1 essai(s) par scénario — machine de test : M-01

| Scénario | Essai | Résultat | Mesures |
|---|---|---|---|
| 6. Faux positifs (aucune panne injectée) | 1 | ❌ | {'reglage': 'Z_WARN=3.5 skip=20', 'machines': 3, 'observation_min': 30.0, 'fausses_alertes': 3, 'par_heure': 6.0, 'par_machine_et_heure': 2.0, 'duree_moyenne_s': 4.4, 'duree_max_s': 5.0, 'dont_crit': 0, 'dont_silence': 2, 'causes': {'ecart_statistique': 1, 'silence': 2}, 'pause_pc_s': 29, 'detail': ["M-03 WARN ['rpm_zscore>3.5'] 5.0s", "M-01 SILENT ['no_data>15s'] 4.0s", "M-02 SILENT ['no_data>15s'] 4.0s"]} |

## Moyennes sur les essais

