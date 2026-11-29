#!/usr/bin/env python3
"""Lance les tests de charge Locust et mesure : débit accepté, latence de l'API,
latence de bout en bout (received_at - timestamp), longueur des files RabbitMQ,
perte éventuelle et temps de rattrapage.

Exemples :
  python tests/load/run_load.py --rates 100 500 1000 --label storage-x1
  python tests/load/run_load.py --cleanup
"""
import argparse
import base64
import csv
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "docs" / "tests" / "results"
SUMMARY = ROOT / "docs" / "tests" / "RESULTATS.md"

PG_USER = os.environ.get("POSTGRES_USER", "admin")
PG_DB = os.environ.get("POSTGRES_DB", "maintenance")
RMQ_USER = os.environ.get("RABBITMQ_USER", "admin")
RMQ_PASS = os.environ.get("RABBITMQ_PASSWORD", "admin123")
MACHINES = os.environ.get("MACHINES", "M-04,M-05").split(",")
IN_LIST = "(" + ",".join(f"'{m}'" for m in MACHINES) + ")"
QUEUES = ["q.storage", "q.monitoring", "q.health.store", "q.alerts"]

HEADER = """# Résultats des tests de charge

Machines de test : M-04 et M-05. Chaque ligne = un essai Locust.

- **Acceptées** : mesures confirmées (202) par l'ingestion
- **En base** : lignes retrouvées dans `measurements` ; **Trous seq / doublons** = vérification par `seq` sur la durée de l'essai (0 / 0 = aucune perte, aucun doublon ; En base peut dépasser Acceptées de quelques requêtes encore en vol à l'arrêt de Locust)
- **API** : latence HTTP par requête (p50 / p95 / p99, ms)
- **Bout en bout** : `received_at` - `timestamp` de la mesure (p50 / p95 / p99, ms)
- **File max** : longueur maximale de q.storage / q.monitoring
- **Rattrapage** : secondes entre la fin du test et la fin de l'insertion en base

| Essai | Cible (mes/s) | Acceptées | En base | Trous seq / doublons | Débit réel (mes/s) | API (ms) | Bout en bout (ms) | File max | Rattrapage (s) |
|---|---|---|---|---|---|---|---|---|---|
"""


def psql(sql):
    r = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql",
         "-U", PG_USER, "-d", PG_DB, "-At", "-F", "|", "-c", sql],
        cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("Erreur SQL : " + r.stderr)
    return r.stdout.strip()


def queue_depths():
    out = {}
    token = base64.b64encode(f"{RMQ_USER}:{RMQ_PASS}".encode()).decode()
    for q in QUEUES:
        req = urllib.request.Request(f"http://localhost:15672/api/queues/%2F/{q}")
        req.add_header("Authorization", f"Basic {token}")
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                out[q] = json.load(r).get("messages", 0)
        except Exception:
            out[q] = -1
    return out


class Sampler(threading.Thread):
    """Relève la longueur des files toutes les 2 secondes."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.path = path
        self.stop_flag = threading.Event()
        self.max = {q: 0 for q in QUEUES}

    def run(self):
        t0 = time.time()
        with open(self.path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["seconds"] + QUEUES)
            while not self.stop_flag.is_set():
                d = queue_depths()
                for q in QUEUES:
                    self.max[q] = max(self.max[q], d[q])
                w.writerow([round(time.time() - t0)] + [d[q] for q in QUEUES])
                f.flush()
                self.stop_flag.wait(2)


def count_rows(start):
    sql = (f"SELECT count(*) FROM measurements WHERE machine_id IN {IN_LIST} "
           f"AND received_at >= '{start}'::timestamptz")
    return int(psql(sql) or 0)


def wait_drain(start, timeout=300):
    """Attend que q.storage soit vide et que le nombre de lignes ne bouge plus."""
    t0 = time.time()
    last = -1
    while time.time() - t0 < timeout:
        n = count_rows(start)
        if queue_depths()["q.storage"] == 0 and n == last:
            break
        last = n
        time.sleep(2)
    return round(time.time() - t0)


def run_one(rate, a):
    RESULTS.mkdir(parents=True, exist_ok=True)
    prefix = RESULTS / f"{a.label}_rate{rate}"
    env = {**os.environ, "RATE": str(rate), "BATCH": str(a.batch),
           "USERS": str(a.users), "MACHINES": ",".join(MACHINES)}
    start = psql("SELECT now()")
    sampler = Sampler(f"{prefix}_queues.csv")
    sampler.start()
    print(f"\n=== {a.label} : {rate} mesures/s pendant {a.duration} s ===", flush=True)
    subprocess.run(
        [sys.executable, "-m", "locust", "-f", str(ROOT / "tests" / "load" / "locustfile.py"),
         "--headless", "-u", str(a.users), "-r", str(a.users), "-t", f"{a.duration}s",
         "--host", "http://localhost:8000", "--csv", str(prefix), "--only-summary"],
        env=env, cwd=ROOT)
    drain = wait_drain(start)
    sampler.stop_flag.set()
    sampler.join()

    with open(f"{prefix}_stats.csv", newline="") as f:
        agg = next(r for r in csv.DictReader(f) if r["Name"] == "Aggregated")
    req, fail = int(agg["Request Count"]), int(agg["Failure Count"])
    accepted = (req - fail) * a.batch
    api = f'{agg["50%"]} / {agg["95%"]} / {agg["99%"]}'

    sql = f"""SELECT count(*),
      round((percentile_cont(0.5) WITHIN GROUP (ORDER BY lat))::numeric, 0),
      round((percentile_cont(0.95) WITHIN GROUP (ORDER BY lat))::numeric, 0),
      round((percentile_cont(0.99) WITHIN GROUP (ORDER BY lat))::numeric, 0)
    FROM (SELECT extract(epoch FROM (received_at - "timestamp")) * 1000 AS lat
          FROM measurements
          WHERE machine_id IN {IN_LIST} AND received_at >= '{start}'::timestamptz) t"""
    n, p50, p95, p99 = (psql(sql).split("|") + ["", "", "", ""])[:4]

    sql2 = (f"SELECT coalesce(sum(mx - mn + 1 - c), 0), coalesce(sum(c - d), 0) FROM ("
            f"SELECT count(*) c, count(DISTINCT seq) d, max(seq) mx, min(seq) mn "
            f"FROM measurements WHERE machine_id IN {IN_LIST} "
            f"AND received_at >= '{start}'::timestamptz GROUP BY machine_id) t")
    gaps, dups = psql(sql2).split("|")
    line = (f"| {a.label} | {rate} | {accepted} | {n} | {gaps} / {dups} | "
            f"{round(accepted / a.duration)} | {api} | {p50} / {p95} / {p99} | "
            f"{sampler.max['q.storage']} / {sampler.max['q.monitoring']} | {drain} |\n")
    if not SUMMARY.exists():
        SUMMARY.write_text(HEADER, encoding="utf-8")
    with open(SUMMARY, "a", encoding="utf-8") as f:
        f.write(line)
    print("Résultat :", line, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rates", type=int, nargs="+", default=[100, 500, 1000])
    ap.add_argument("--duration", type=int, default=60)
    ap.add_argument("--batch", type=int, default=10)
    ap.add_argument("--users", type=int, default=50)
    ap.add_argument("--label", default="storage-x1")
    ap.add_argument("--cleanup", action="store_true",
                    help="supprime les données de test (M-04, M-05)")
    a = ap.parse_args()

    if a.cleanup:
        psql(f"DELETE FROM measurements WHERE machine_id IN {IN_LIST}; "
             f"DELETE FROM health_scores WHERE machine_id IN {IN_LIST}; "
             f"DELETE FROM alerts WHERE machine_id IN {IN_LIST};")
        psql("VACUUM ANALYZE measurements")  # récupère la place des lignes supprimées
        print("Données de test supprimées.")
        return

    try:
        urllib.request.urlopen("http://localhost:8000/health", timeout=3)
    except Exception:
        sys.exit("L'ingestion ne répond pas sur http://localhost:8000 (docker compose up -d ?)")

    for rate in a.rates:
        run_one(rate, a)
        time.sleep(5)


if __name__ == "__main__":
    main()
