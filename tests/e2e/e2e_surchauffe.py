"""Test de bout en bout : une surchauffe injectée dans le simulateur doit
traverser tout le système (monitoring, alertes, base, query-api) et remettre la
machine à l'état normal après le resume.

Utilise uniquement la bibliothèque standard de Python (rien à installer).
Variables d'environnement facultatives : SIMULATOR_URL, API_URL, MACHINE, TIMEOUT_S.
"""
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

SIMULATOR = os.environ.get("SIMULATOR_URL", "http://localhost:8001")
API = os.environ.get("API_URL", "http://localhost:8002")
MACHINE = os.environ.get("MACHINE", "M-01")
TIMEOUT = float(os.environ.get("TIMEOUT_S", "180"))
POLL_S = 2.0

results = []  # (nom du contrôle, réussi, détail)


def call(url, method="GET"):
    req = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"[{'OK' if ok else 'ÉCHEC'}] {name} {detail}".rstrip())
    return ok


def machine_state():
    for m in call(f"{API}/machines"):
        if m["machine_id"] == MACHINE:
            return m["state"], m
    return None, None


def wait_for(condition, timeout):
    """Interroge toutes les POLL_S secondes ; renvoie (résultat, secondes écoulées)."""
    start = time.monotonic()
    while True:
        value = condition()
        if value:
            return value, time.monotonic() - start
        if time.monotonic() - start > timeout:
            return None, time.monotonic() - start
        time.sleep(POLL_S)


def main():
    # 0. Préparation : la machine existe, elle est normale et en bonne santé
    try:
        modes = call(f"{SIMULATOR}/machines")
    except Exception as e:
        print(f"Simulateur injoignable ({SIMULATOR}) : {e}")
        return 1
    if not check(f"{MACHINE} existe dans le simulateur", MACHINE in modes):
        return 1
    call(f"{SIMULATOR}/machines/{MACHINE}/resume", "POST")
    ok, _ = wait_for(lambda: machine_state()[0] == "OK", 90)
    if not check(f"{MACHINE} est à l'état OK avant le test", bool(ok)):
        return 1
    ids_before = {a["id"] for a in call(f"{API}/alerts")}

    # 1. Injection de la panne
    t0 = datetime.now(timezone.utc)
    t0_mono = time.monotonic()
    call(f"{SIMULATOR}/machines/{MACHINE}/mode/overheat", "POST")
    print(f"Surchauffe injectée à {t0:%H:%M:%S} UTC")
    try:
        # 2. Le monitoring change l'état de la machine
        state, secs = wait_for(lambda: machine_state()[0] in ("WARN", "CRIT") and machine_state()[0], TIMEOUT)
        check("L'état passe à WARN ou CRIT", bool(state), f"({state}, +{secs:.0f} s)" if state else f"(aucun changement en {TIMEOUT:.0f} s)")

        # 3. Une nouvelle alerte de température est créée
        def new_alert():
            for a in call(f"{API}/alerts"):
                if a["id"] not in ids_before and a["machine_id"] == MACHINE and a["type"] == "temperature":
                    return a
            return None
        alert, _ = wait_for(new_alert, 60)
        if check("Une alerte de température est créée", bool(alert)):
            created = datetime.fromisoformat(alert["created_at"])
            delay = (created - t0).total_seconds()
            check("L'alerte est active et a une gravité", alert["status"] == "active" and bool(alert["severity"]),
                  f"(gravité {alert['severity']}, créée {delay:.0f} s après la commande)")
    finally:
        # 4. Retour à la normale, même si un contrôle a échoué
        call(f"{SIMULATOR}/machines/{MACHINE}/resume", "POST")
        print("Machine remise en marche (resume)")

    ok, secs = wait_for(lambda: machine_state()[0] == "OK", TIMEOUT)
    check("La machine revient à l'état OK", bool(ok), f"(+{secs:.0f} s après le resume)")

    def alerts_resolved():
        mine = [a for a in call(f"{API}/alerts") if a["id"] not in ids_before and a["machine_id"] == MACHINE]
        return bool(mine) and all(a["status"] == "resolved" for a in mine)
    ok, _ = wait_for(alerts_resolved, 90)
    check("Les alertes créées sont résolues", bool(ok))

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} contrôles réussis, durée {time.monotonic() - t0_mono:.0f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
