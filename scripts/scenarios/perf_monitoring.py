"""Performance du monitoring-service : débit maximal d'UNE instance.

Le script publie des mesures valides directement dans la file `q.monitoring` (le monitoring est donc
mesuré seul, sans l'ingestion ni le stockage) à des débits croissants, puis relève pour chaque palier :
  - le débit réellement émis et le débit traité par le monitoring,
  - le retard accumulé dans la file (messages en attente) et le temps pour le résorber,
  - la durée moyenne de traitement d'une mesure (métrique Prometheus du service),
  - l'utilisation du processeur du conteneur.
Un palier « tient » si, à la fin de l'émission, le retard est inférieur à une demi-seconde de trafic.

Usage (depuis la racine du dépôt, services démarrés) :
    python scripts/scenarios/perf_monitoring.py
    python scripts/scenarios/perf_monitoring.py --rates 50 100 200 400 800 1600 --duration 20
Résultats : docs/tests/perf_monitoring.md, .csv et .png (si matplotlib est installé).

ATTENTION : le test sature volontairement le monitoring et crée des machines fictives PERF-01... (qui
passent en SILENT à la fin, donc des alertes `no_data`). À lancer sur un environnement de test.
"""
import argparse
import csv
import json
import os
import random
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone

import pika

HOST = os.getenv("RABBITMQ_HOST", "localhost")
USER = os.getenv("RABBITMQ_USER", "admin")
PASSWORD = os.getenv("RABBITMQ_PASSWORD", "admin123")
QUEUE = "q.monitoring"


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


# ---------------------------------------------------------------- fonctions pures (testées hors ligne)
def parse_metric(text, name):
    """Valeur d'une métrique au format texte Prometheus (None si absente)."""
    m = re.search(r"^" + re.escape(name) + r"(?:\{[^}]*\})?\s+([0-9.eE+-]+)\s*$", text, re.M)
    return float(m.group(1)) if m else None


def verdict(rate_emis, backlog_fin):
    """« tient » : à la fin de l'émission, le retard ne dépasse pas une demi-seconde de trafic."""
    return "tient" if backlog_fin <= 0.5 * rate_emis else "sature"


def make_message(machine_id, seq, rng):
    """Mesure conforme au contrat (docs/contrat.md), valeurs normales : aucune alerte attendue."""
    return json.dumps({
        "message_id": str(uuid.uuid4()), "machine_id": machine_id, "seq": seq,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), "status": "running",
        "values": {"temperature_c": round(rng.gauss(70, 1.5), 2), "vibration_mms": round(max(rng.gauss(3.5, 0.3), 0), 2),
                   "power_kw": round(max(rng.gauss(22, 1), 0), 2), "rpm": round(max(rng.gauss(2980, 15), 0))}})


def level_row(rate, sent, duration, d0, d_end, d_max, drain_s, cpu, mean_ms):
    """Ligne de résultat d'un palier. Débit traité = émis moins le retard gagné pendant le palier
    (les messages remis au consommateur mais pas encore acquittés, au plus `prefetch`, sont ignorés)."""
    rate_emis = sent / duration
    backlog = max(0, d_end - d0)
    return {"debit_cible": rate, "debit_emis": round(rate_emis, 1),
            "debit_traite": round(max(0.0, (sent - backlog) / duration), 1),
            "retard_fin": backlog, "retard_max": max(0, d_max - d0),
            "resorption_s": drain_s, "cpu_pct": cpu, "temps_moyen_ms": mean_ms,
            "verdict": verdict(rate_emis, backlog)}


# ---------------------------------------------------------------- accès au système
def monitoring_metrics():
    """Compteurs Prometheus du monitoring, lus dans le conteneur (None si indisponible)."""
    code = ("import urllib.request;"
            "print(urllib.request.urlopen('http://localhost:9102/metrics',timeout=3).read().decode())")
    try:
        out = subprocess.run(["docker", "compose", "exec", "-T", "monitoring-service", "python", "-c", code],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    c = parse_metric(out, "monitoring_process_seconds_count")
    s = parse_metric(out, "monitoring_process_seconds_sum")
    return None if c is None or s is None else {"count": c, "sum": s}


def cpu_percent():
    try:
        cid = subprocess.run(["docker", "compose", "ps", "-q", "monitoring-service"], capture_output=True,
                             text=True, timeout=20).stdout.strip()
        out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.CPUPerc}}", cid],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        return float(out.rstrip("%"))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def depth(ch):
    return ch.queue_declare(QUEUE, passive=True).method.message_count


def connect():
    cred = pika.PlainCredentials(USER, PASSWORD)
    conn = pika.BlockingConnection(pika.ConnectionParameters(HOST, credentials=cred, heartbeat=120))
    return conn, conn.channel()


# ---------------------------------------------------------------- un palier de charge
def run_level(ch, rate, duration, machines, seqs, rng):
    props = pika.BasicProperties(delivery_mode=2, content_type="application/json")
    d0 = depth(ch)
    m0 = monitoring_metrics()
    cpu_box = {}
    threading.Timer(duration / 2, lambda: cpu_box.update(v=cpu_percent())).start()
    tick, sent, carry, d_max = 0.01, 0, 0.0, d0
    t0 = time.perf_counter()
    next_t, next_sample, end = t0, t0 + 1.0, t0 + duration
    while True:
        now = time.perf_counter()
        if now >= end:
            break
        if now < next_t:
            time.sleep(min(0.002, next_t - now))
            continue
        carry += rate * tick
        n, carry = int(carry), carry - int(carry)
        for _ in range(n):
            mid = machines[sent % len(machines)]
            seqs[mid] += 1
            ch.basic_publish("", QUEUE, make_message(mid, seqs[mid], rng), props)
            sent += 1
        next_t += tick
        if now >= next_sample:
            d_max = max(d_max, depth(ch))
            next_sample += 1.0
    elapsed = time.perf_counter() - t0
    d_end = depth(ch)
    m1 = monitoring_metrics()
    d_max = max(d_max, d_end)
    # résorption du retard (purge si elle dépasse 2 minutes, pour ne pas fausser le palier suivant)
    t1, drain = time.time(), None
    while time.time() - t1 < 120:
        if depth(ch) <= d0 + 5:
            drain = round(time.time() - t1, 1)
            break
        time.sleep(1)
    if drain is None:
        ch.queue_purge(QUEUE)
        log("  retard non résorbé en 120 s : file purgée")
    mean_ms = None
    if m0 and m1 and m1["count"] > m0["count"]:
        mean_ms = round(1000 * (m1["sum"] - m0["sum"]) / (m1["count"] - m0["count"]), 3)
    return level_row(rate, sent, elapsed, d0, d_end, d_max, drain, cpu_box.get("v"), mean_ms)


# ---------------------------------------------------------------- rapport
def write_report(rows, prefix, duration, machines, note=""):
    os.makedirs(os.path.dirname(prefix) or ".", exist_ok=True)
    with open(prefix + ".csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    ok = [r for r in rows if r["verdict"] == "tient"]
    capacite = max((r["debit_traite"] for r in ok), default=None)
    sat = next((r for r in rows if r["verdict"] == "sature"), None)
    with open(prefix + ".md", "w", encoding="utf-8") as f:
        f.write("# Performance du monitoring-service (une instance)\n\n")
        f.write(f"Date : {datetime.now():%Y-%m-%d %H:%M} — {duration:g} s par palier — {machines} machines fictives — "
                "mesures publiées directement dans `q.monitoring`.\n\n")
        if note:
            f.write(f"Condition : {note}\n\n")
        f.write("| Débit visé (mes/s) | Débit émis | Débit traité | Retard en fin de palier | Retard max | "
                "Résorption (s) | CPU du conteneur (%) | Temps moyen par mesure (ms) | Verdict |\n|---|---|---|---|---|---|---|---|---|\n")
        for r in rows:
            f.write(f"| {r['debit_cible']} | {r['debit_emis']} | {r['debit_traite']} | {r['retard_fin']} | {r['retard_max']} | "
                    f"{r['resorption_s']} | {r['cpu_pct']} | {r['temps_moyen_ms']} | {r['verdict']} |\n")
        f.write("\n")
        if sat and capacite is not None:
            f.write(f"**Débit soutenu par une instance : environ {capacite:g} mesures/s** (plus haut palier qui tient).\n")
        elif capacite is not None:
            f.write(f"**Aucun palier n'a saturé le monitoring : il soutient au moins {capacite:g} mesures/s.** "
                    "C'est une borne basse, pas sa capacité maximale : relancer avec des débits plus élevés ou une limite de processeur.\n")
        if sat:
            f.write(f"Premier palier saturé : {sat['debit_cible']} mesures/s (retard de {sat['retard_fin']} messages en fin de palier).\n")
        limites = [r["debit_cible"] for r in rows if r["debit_emis"] < 0.95 * r["debit_cible"]]
        if limites:
            f.write(f"\nATTENTION : le générateur de charge n'atteint pas le débit visé aux paliers {limites} "
                    "(débit émis inférieur de plus de 5 %) : ces paliers ne donnent qu'une borne basse.\n")
        f.write("\nUn palier « tient » si le retard en fin d'émission est inférieur à une demi-seconde de trafic. "
                "Le débit traité est estimé comme (messages émis − retard gagné) / durée, à `prefetch` messages près.\n")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        x = [r["debit_cible"] for r in rows]
        fig, ax = plt.subplots(1, 2, figsize=(10, 4))
        ax[0].plot(x, [r["debit_traite"] for r in rows], "o-", label="débit traité")
        ax[0].plot(x, x, "--", color="grey", label="débit visé")
        ax[0].set_xlabel("débit visé (mesures/s)")
        ax[0].set_ylabel("mesures/s")
        ax[0].set_title("Débit traité par une instance")
        ax[0].legend()
        ax[1].bar([str(v) for v in x], [r["retard_fin"] for r in rows], color="#d6322f")
        ax[1].set_xlabel("débit visé (mesures/s)")
        ax[1].set_ylabel("messages en attente")
        ax[1].set_title("Retard en fin de palier")
        fig.tight_layout()
        fig.savefig(prefix + ".png", dpi=130)
    except ImportError:
        log("matplotlib absent : pas de graphique (pip install matplotlib)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rates", type=int, nargs="+", default=[50, 100, 200, 400, 800, 1600])
    ap.add_argument("--duration", type=float, default=20.0, help="secondes par palier")
    ap.add_argument("--machines", type=int, default=20)
    ap.add_argument("--out", default="docs/tests/perf_monitoring")
    ap.add_argument("--note", default="", help="condition d'exécution à inscrire dans le rapport (ex. limite de processeur)")
    a = ap.parse_args()
    rng = random.Random(42)
    machines = [f"PERF-{i:02d}" for i in range(1, a.machines + 1)]
    seqs = {m: 0 for m in machines}
    conn, ch = connect()
    try:
        qi = ch.queue_declare(QUEUE, passive=True).method
        if qi.consumer_count < 1:
            raise SystemExit("q.monitoring n'a aucun consommateur : le monitoring-service tourne-t-il ?")
        log(f"{qi.message_count} message(s) en attente au départ, {a.machines} machines fictives")
        rows = []
        for rate in a.rates:
            log(f"palier {rate} mesures/s pendant {a.duration:g} s ...")
            r = run_level(ch, rate, a.duration, machines, seqs, rng)
            rows.append(r)
            log(f"  émis {r['debit_emis']}/s, traité {r['debit_traite']}/s, retard {r['retard_fin']}, "
                f"résorption {r['resorption_s']} s, CPU {r['cpu_pct']} %, {r['temps_moyen_ms']} ms/mesure -> {r['verdict']}")
            time.sleep(5)
        write_report(rows, a.out, a.duration, a.machines, a.note)
        log(f"résultats écrits : {a.out}.md / .csv / .png")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
