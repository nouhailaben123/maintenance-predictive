"""Test de charge de l'ingestion : POST /measures/batch avec un débit cible (mesures/s)."""
import os
import random
import time
import uuid
from datetime import datetime, timezone

import gevent
from locust import HttpUser, constant_throughput, task

RATE = float(os.environ.get("RATE", "100"))    # mesures par seconde (total)
BATCH = int(os.environ.get("BATCH", "10"))     # mesures par requête HTTP
USERS = int(os.environ.get("USERS", "50"))     # utilisateurs virtuels
API_KEY = os.environ.get("API_KEY", "dev-key")
MACHINES = os.environ.get("MACHINES", "M-04,M-05").split(",")

# seq part d'une valeur liée à l'heure : il ne revient jamais en arrière entre deux essais
_seq = {m: int(time.time() * 1000) for m in MACHINES}
_counter = 0


def make_measure():
    global _counter
    machine = MACHINES[_counter % len(MACHINES)]
    _counter += 1
    _seq[machine] += 1
    return {
        "message_id": str(uuid.uuid4()),
        "machine_id": machine,
        "seq": _seq[machine],
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "status": "running",
        "values": {
            "temperature_c": round(random.uniform(68, 72), 2),
            "vibration_mms": round(random.uniform(3.2, 4.2), 2),
            "power_kw": round(random.uniform(21, 23), 2),
            "rpm": random.randint(2950, 3000),
        },
    }


class Ingestion(HttpUser):
    # chaque utilisateur envoie RATE / BATCH / USERS requêtes par seconde
    wait_time = constant_throughput(RATE / BATCH / USERS)

    def on_start(self):
        # décale le premier envoi de chaque utilisateur : évite les rafales synchronisées
        gevent.sleep(random.uniform(0, BATCH * USERS / RATE))

    @task
    def send(self):
        headers = {"X-API-Key": API_KEY}
        if BATCH == 1:
            url, body, name = "/measures", make_measure(), "POST /measures"
        else:
            url = "/measures/batch"
            body = {"measures": [make_measure() for _ in range(BATCH)]}
            name = f"POST /measures/batch (x{BATCH})"
        with self.client.post(url, json=body, headers=headers, name=name, catch_response=True) as r:
            if r.status_code == 202:
                r.success()
            else:
                r.failure(f"HTTP {r.status_code}")
