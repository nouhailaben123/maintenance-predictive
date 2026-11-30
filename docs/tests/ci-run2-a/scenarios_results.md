# Résultats des scénarios de panne

Date : 2026-11-30 00:14 — 1 essai(s) par scénario — machine de test : M-01

| Scénario | Essai | Résultat | Mesures |
|---|---|---|---|
| 1. Surchauffe | 1 | ✅ | {'delai_warn_s': 8.0, 'delai_crit_s': 15.1, 'raisons_crit': ['temperature_crit'], 'etats': 'OK->WARN->CRIT', 'alertes_en_base': 1, 'retour_ok_s': 5.0} |
| 2. Dérive de vibration | 1 | ✅ | {'premier_etat': 'WARN', 'raisons': ['vibration_zscore>3.5'], 'delai_detection_s': 17.6, 'limite_warn_franchie_apres_s': 37.6, 'avance_sur_limite_warn_s': 20.1, 'limite_crit_franchie_apres_s': 86.8, 'avance_sur_limite_crit_s': 69.3, 'retour_ok_s': 26.1} |
| 3. Machine silencieuse | 1 | ✅ | {'delai_silent_s': 15.6, 'raisons': ['no_data>15s'], 'score': 0, 'delai_reprise_s': 0.5, 'alertes_en_base': 1} |
| 4. Arrêt de storage-service | 1 | ✅ | {'file_pendant_arret': 94, 'publiees_pendant_arret': 138, 'rattrapage_s': 5.6, 'manquants': 0, 'doublons': 0, 'mesures_vues': 181, 'faux_silent_apres_redemarrage': 0, 'changements_etat_apres_redemarrage': 0, 'base': {'db_manquants': 0, 'db_doublons': 0}, 'publiees_uniques': 157, 'retrouvees_en_base': 157, 'perdues_avant_la_base': 0} |
| 4. Arrêt de monitoring-service | 1 | ✅ | {'file_pendant_arret': 94, 'publiees_pendant_arret': 138, 'rattrapage_s': 5.1, 'manquants': 0, 'doublons': 0, 'mesures_vues': 180, 'faux_silent_apres_redemarrage': 0, 'changements_etat_apres_redemarrage': 0, 'seq_trous_vus_par_monitoring': 0.0, 'doublons_ignores_par_monitoring': 114.0, 'log_fenetres_reconstruites': True} |
| 5. RabbitMQ coupé + message invalide | 1 | ✅ | {'ingestion_pendant_coupure': 503, 'refus_503_vus_par_ingestion': 20, 'retries_vus_dans_logs_simulateur': 0, 'rabbitmq_pret_s': 5.5, 'monitoring_reconnecte_s': 13.6, 'flux_repris_apres_s': 5.5, 'dlq_apres_s': 5.0, 'manquants': 0, 'doublons': 0, 'mesures_vues': 54} |

## Moyennes sur les essais

