# Simulation du réglage du détecteur statistique (z-score)

Script : `scripts/analysis/simulation_reglage.py` (utilise le vrai moteur `services/monitoring-service/app`
et le même bruit gaussien que `machine-simulator`). 24 machine-heures simulées et 300 dérives par réglage.

Dérive simulée : vibration +0,05 mm/s par seconde ; la limite fixe d'avertissement est à 6 mm/s.

| Z_WARN | BASELINE_SKIP_LAST | ESCALATE_CONFIRM | Fausses alertes / h (3 machines) | Dérive prévenue avant la limite | Détection (médiane) | Avance moyenne |
|---|---|---|---|---|---|---|
| 3,0 (actuel) | 10 (actuel) | 2 (actuel) | 4,25 | 99 % | 20 s | 24,1 s |
| 3,0 | 10 | 3 | 0,00 | 77 % | 26 s | 21,0 s |
| 3,0 | 20 | 2 | 6,25 | 100 % | 18 s | 26,0 s |
| 3,0 | 20 | 3 | 0,12 | 100 % | 22 s | 22,7 s |
| 3,25 | 10 | 2 | 1,38 | 86 % | 22 s | 22,6 s |
| 3,25 | 10 | 3 | 0,00 | 53 % | 33 s | 20,6 s |
| 3,25 | 20 | 2 | 1,50 | 100 % | 20 s | 24,4 s |
| 3,25 | 20 | 3 | 0,00 | 100 % | 23 s | 21,1 s |
| 3,5 | 10 | 2 | 0,25 | 69 % | 25 s | 22,0 s |
| 3,5 | 10 | 3 | 0,00 | 31 % | 52 s | 21,3 s |
| **3,5** | **20** | **2** | **0,38** | **100 %** | **22 s** | **22,8 s** |
| 3,5 | 20 | 3 | 0,00 | 99 % | 25 s | 19,4 s |
| 4,0 | 10 | 2 | 0,00 | 30 % | 49 s | 21,8 s |
| 4,0 | 10 | 3 | 0,00 | 8 % | 54 s | 21,8 s |
| 4,0 | 20 | 2 | 0,00 | 98 % | 25 s | 19,6 s |
| 4,0 | 20 | 3 | 0,00 | 75 % | 31 s | 15,3 s |

![Compromis du détecteur : fausses alertes par heure et dérive prévenue, 16 réglages](reglage_compromis.png)

Graphique produit par `scripts/analysis/graphiques_reglage.py` à partir de ce tableau : le meilleur réglage est en haut à gauche (peu de fausses alertes, dérive toujours prévenue).

## Validité du modèle : comparaison avec les mesures réelles

| Réglage | Simulation | Mesure réelle (Docker) |
|---|---|---|
| 3,0 / 10 / 2 : fausses alertes | 4,25 / h | 8 / h (4 en 30 min ; intervalle de confiance large : 2 à 20 / h) |
| 3,0 / 10 / 2 : dérive prévenue | 99 % | 3 essais sur 3 |
| 3,5 / 10 / 2 : fausses alertes | 0,25 / h | 0 en 30 min |
| 3,5 / 10 / 2 : dérive prévenue | 69 % | 2 essais sur 3 (le 3ᵉ détecté par la limite fixe, 6,6 s après son franchissement) |

## Lecture

- Un Z_WARN plus strict supprime les fausses alertes, mais **rate une partie des dérives** : le z-score doit
  réagir avant que la dérive ne « contamine » sa propre référence (la référence n'exclut que les 10 dernières
  mesures ; une dérive lente finit par en faire partie, l'écart-type grossit et le z-score plafonne).
- Exclure davantage de mesures récentes de la référence (`BASELINE_SKIP_LAST = 20`) retarde cette contamination :
  à Z_WARN = 3,5, la dérive est prévenue dans 100 % des essais (contre 69 %), avec seulement 0,38 fausse alerte
  par heure (contre 4,25 aujourd'hui) et une détection médiane de 22 s (contre 20 s).
- Réglage retenu pour validation : **Z_WARN = 3,5 et BASELINE_SKIP_LAST = 20**, ESCALATE_CONFIRM inchangé (2), ce
  qui ne retarde pas la détection des dépassements de limites fixes (surchauffe).

## Validation sur Docker du réglage retenu (Z_WARN = 3,5, BASELINE_SKIP_LAST = 20)

**Scénario 2, 3 essais** (`run8_derive_z35_skip20.md`) : la dérive est toujours prévenue par le z-score.

| Réglage | Détection (moyenne) | Avance sur la limite WARN | Avance sur la limite CRIT |
|---|---|---|---|
| Ancien : Z 3,0, skip 10 (3 essais) | 25,5 s | 19,4 s | 58,5 s |
| Z 3,5, skip 10 (3 essais, 1 raté) | 41,1 s (63 s pour le raté) | 8,3 à 23,6 s, −6,6 s pour le raté | 31,5 à 60,3 s |
| **Z 3,5, skip 20 (3 essais)** | **19,2 s** (23,4 / 15,3 / 18,9) | **25,1 s** (21,1 / 32,7 / 21,4) | **71,6 s** (65,1 / 75,6 / 74,0) |

![Avance de la détection sur la limite d'avertissement, mesurée sur Docker](reglage_avance.png)

**Coût mesuré** : le retour à `OK` après la fin de la panne est plus lent (26,5 à 29,5 s au lieu de 5 à 24 s),
car la référence contient encore la dérive pendant environ 40 s.

**Scénario 6, 30 minutes** (`run9_faux_positifs_z35_skip20.md`) : une seule fausse alerte du détecteur
(M-03, `rpm_zscore>3.5`, 5 s). La mesure est entachée d'un arrêt du système d'environ 30 s (détecté par le
script) pendant lequel M-01 et M-02 ont été déclarées `SILENT` 4 s chacune (plus de 15 s sans données) : ce sont des
artefacts de l'interruption, pas de fausses alertes statistiques. La mesure est à refaire si le temps le permet ;
elle est compatible avec la simulation (0,38 fausse alerte par heure, soit environ 0,2 attendue en 30 min).

## Limites

- Bruit gaussien indépendant (celui du simulateur) : de vraies machines ont un bruit autocorrélé et des régimes de
  fonctionnement variables.
- Une seule forme de panne simulée (rampe linéaire de 0,05 mm/s par seconde) ; une dérive plus lente ou plus
  rapide donnerait d'autres chiffres.
- Taux de fausses alertes très faibles : ils reposent sur peu d'événements (24 machine-heures), donc ils sont
  indicatifs ; les ordres de grandeur entre réglages sont en revanche nets.
