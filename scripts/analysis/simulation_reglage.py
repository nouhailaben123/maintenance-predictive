"""Simulation hors ligne du réglage du monitoring, avec le VRAI moteur (services/monitoring-service/app).

Compare Z_WARN, BASELINE_SKIP_LAST et ESCALATE_CONFIRM avec le bruit du simulateur de machines :
  - fausses alertes par heure (3 machines, aucune panne),
  - détection d'une dérive lente de vibration (+0,05 mm/s par seconde) : part des essais où le z-score
    prévient AVANT la limite fixe (6 mm/s), délai médian, avance moyenne.

Usage (depuis la racine du dépôt, avec le venv du monitoring) :
    python scripts/analysis/simulation_reglage.py 6 300
      6   = heures simulées par réglage et par graine (4 graines => 24 machine-heures)
      300 = nombre d'essais de dérive par réglage
Durée : environ 3 minutes. Résultats commentés dans docs/tests/simulation_reglage.md
"""
import itertools
import logging
import random
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "monitoring-service"))
from app import config as cfg                      # noqa: E402
from app.engine import Engine                      # noqa: E402
from app.scoring import Limits                     # noqa: E402
from app.window import Sample                      # noqa: E402

logging.disable(logging.CRITICAL)                   # pas de journaux du moteur pendant la simulation
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
THRESH = {"default": {"temperature_c": Limits(None, 80, None, 90), "vibration_mms": Limits(None, 6, None, 8),
                      "power_kw": Limits(None, 30, None, 35), "rpm": Limits(2500, 3500, 2000, 4000)}}


def make_engine():
    e = Engine()
    e.thresholds = THRESH
    return e


def sample(i, rng, drift=0.0):
    """Une mesure par seconde, même bruit gaussien que machine-simulator/simulator.py."""
    v = {"temperature_c": round(rng.gauss(70, 1.5), 2),
         "vibration_mms": round(max(rng.gauss(3.5, 0.3) + drift, 0), 2),
         "power_kw": round(max(rng.gauss(22, 1), 0), 2),
         "rpm": round(max(rng.gauss(2980, 15), 0))}
    return Sample(f"m{i}", "M", i, T0 + timedelta(seconds=i), "running", v), v


def false_alarms(hours, seed):
    """Nombre de passages OK -> WARN/CRIT pour une machine saine pendant `hours` heures."""
    rng, e = random.Random(seed), make_engine()
    prev, count = None, 0
    for i in range(int(hours * 3600)):
        s, _ = sample(i, rng)
        e.process(s, now=float(i))
        st = e.machines["M"].stable
        if prev == "OK" and st in ("WARN", "CRIT"):
            count += 1
        prev = st
    return count


def drift_trial(seed):
    """Retourne ((seconde de détection, cause), seconde où une mesure atteint la limite de 6 mm/s)."""
    rng, e = random.Random(seed), make_engine()
    for i in range(150):                                  # échauffement : fenêtre pleine de mesures normales
        s, _ = sample(i, rng)
        e.process(s, now=float(i))
    detect = cross = None
    for k in range(1, 200):
        s, v = sample(149 + k, rng, drift=min(k * 0.05, 6))
        e.process(s, now=float(149 + k))
        m = e.machines["M"]
        if cross is None and v["vibration_mms"] >= 6.0:
            cross = k
        if detect is None and m.stable in ("WARN", "CRIT") and any("vib" in r for r in m.reasons):
            detect = (k, "zscore" if any("zscore" in r for r in m.reasons) else "limite")
        if detect and cross:
            break
    return detect, cross


def run(z, skip, confirm, hours, trials):
    cfg.Z_WARN, cfg.BASELINE_SKIP_LAST, cfg.ESCALATE_CONFIRM = z, skip, confirm
    fa = sum(false_alarms(hours, 1000 + s) for s in range(4)) / (4 * hours)        # par machine et par heure
    res = [drift_trial(5000 + t) for t in range(trials)]
    det = [d for d, _ in res if d]
    early = [c - d[0] for d, c in res if d and c and d[1] == "zscore" and d[0] < c]
    z_ok = sum(1 for d, c in res if d and d[1] == "zscore" and c and d[0] < c)
    return {"fa_3machines_h": 3 * fa, "z_avant_limite": 100 * z_ok / trials,
            "detect_median_s": statistics.median(d[0] for d in det) if det else float("nan"),
            "avance_moy_s": statistics.mean(early) if early else float("nan")}


if __name__ == "__main__":
    hours = float(sys.argv[1]) if len(sys.argv) > 1 else 6
    trials = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    print(f"{'Z':>5} {'skip':>4} {'conf':>4} | {'fausses/h (3 mach.)':>20} | {'z avant limite':>14} | "
          f"{'détection méd.':>14} | {'avance moy.':>11}")
    t0 = time.time()
    for z, skip, conf in itertools.product((3.0, 3.25, 3.5, 4.0), (10, 20), (2, 3)):
        r = run(z, skip, conf, hours, trials)
        print(f"{z:>5} {skip:>4} {conf:>4} | {r['fa_3machines_h']:>20.2f} | {r['z_avant_limite']:>13.0f}% | "
              f"{r['detect_median_s']:>13.0f}s | {r['avance_moy_s']:>10.1f}s", flush=True)
    print(f"durée : {time.time() - t0:.0f} s")
