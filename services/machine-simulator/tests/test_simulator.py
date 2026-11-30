"""Tests du simulateur : pas de réseau, pas de thread, pas de vrai sleep."""
import uuid
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

import simulator


@pytest.fixture(autouse=True)
def clean_state():
    simulator.stop_event.clear()
    for m in simulator.machines.values():
        m.seq, m.mode, m.ticks = 0, "normal", 0
    yield
    simulator.stop_event.clear()


@pytest.fixture
def no_noise(monkeypatch):
    """Bruit gaussien supprimé : gauss(mu, sigma) renvoie mu."""
    monkeypatch.setattr(simulator.random, "gauss", lambda mu, sigma: mu)


@pytest.fixture
def client():
    return TestClient(simulator.app)        # sans « with » : les threads ne démarrent pas


def _machine_in(mode):
    m = simulator.Machine("M-01")
    m.set_mode(mode)
    return m


# ---------------------------------------------------------------- génération des mesures
def test_measure_format():
    m = simulator.Machine("M-01")
    meas = simulator.make_measure(m)
    assert set(meas) == {"message_id", "machine_id", "seq", "timestamp", "status", "values"}
    assert set(meas["values"]) == {"temperature_c", "vibration_mms", "power_kw", "rpm"}
    uuid.UUID(meas["message_id"])
    assert meas["machine_id"] == "M-01"
    assert meas["status"] == "running"
    assert meas["timestamp"].endswith("Z")
    assert datetime.fromisoformat(meas["timestamp"].replace("Z", "+00:00")).tzinfo is not None


def test_seq_increases_by_one_and_message_ids_are_unique():
    m = simulator.Machine("M-01")
    measures = [simulator.make_measure(m) for _ in range(50)]
    assert [x["seq"] for x in measures] == list(range(1, 51))
    assert len({x["message_id"] for x in measures}) == 50


def test_normal_mode_values(no_noise):
    v = simulator.make_measure(simulator.Machine("M-01"))["values"]
    assert v == {"temperature_c": 70, "vibration_mms": 3.5, "power_kw": 22, "rpm": 2980}


def test_overheat_ramps_up_then_caps(no_noise):
    m = _machine_in("overheat")
    temps = [simulator.make_measure(m)["values"]["temperature_c"] for _ in range(40)]
    assert temps[0] == pytest.approx(71.5)           # +1,5 °C par mesure
    assert temps[9] == pytest.approx(85.0)
    assert temps == sorted(temps)                    # montée régulière
    assert temps[-1] == pytest.approx(115.0)         # plafonné à +45 °C
    assert max(temps) > 90                           # franchit warn (80) puis crit (90)


def test_vibration_drift_is_slow_and_capped(no_noise):
    m = _machine_in("vibration_drift")
    vibs = [simulator.make_measure(m)["values"]["vibration_mms"] for _ in range(130)]
    assert vibs[0] == pytest.approx(3.55)            # +0,05 mm/s par mesure
    assert vibs[-1] == pytest.approx(9.5)            # plafonné à +6 mm/s
    assert simulator.make_measure(m)["values"]["temperature_c"] == pytest.approx(70)


def test_idle_mode(no_noise):
    meas = simulator.make_measure(_machine_in("idle"))
    assert meas["status"] == "idle"
    assert meas["values"]["rpm"] == 0
    assert meas["values"]["power_kw"] == pytest.approx(4)


def test_set_mode_restarts_the_progression(no_noise):
    m = _machine_in("overheat")
    for _ in range(10):
        simulator.make_measure(m)
    m.set_mode("overheat")
    assert simulator.make_measure(m)["values"]["temperature_c"] == pytest.approx(71.5)


# ---------------------------------------------------------------- API de pilotage
def test_list_machines(client):
    r = client.get("/machines")
    assert r.status_code == 200
    assert set(r.json()) == set(simulator.machines)
    assert all(v == {"mode": "normal", "seq": 0} for v in r.json().values())


def test_change_mode_then_resume(client):
    r = client.post("/machines/M-01/mode/overheat")
    assert r.status_code == 200
    assert r.json() == {"machine_id": "M-01", "mode": "overheat"}
    assert simulator.machines["M-01"].mode == "overheat"

    r = client.post("/machines/M-01/resume")
    assert r.status_code == 200
    assert simulator.machines["M-01"].mode == "normal"


def test_unknown_machine_gives_404(client):
    assert client.post("/machines/M-99/mode/overheat").status_code == 404
    assert client.post("/machines/M-99/resume").status_code == 404


def test_invalid_mode_gives_400(client):
    r = client.post("/machines/M-01/mode/explosion")
    assert r.status_code == 400
    assert simulator.machines["M-01"].mode == "normal"


# ---------------------------------------------------------------- fiabilité du client
class FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code
        self.text = ""


class ScriptedClient:
    """Renvoie, dans l'ordre, les réponses (ou lève les exceptions) du scénario."""
    def __init__(self, script):
        self.script = list(script)
        self.posts = []

    def post(self, url, json, headers, timeout):
        self.posts.append(json)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return FakeResponse(item)


@pytest.fixture
def sleeps(monkeypatch):
    recorded = []
    monkeypatch.setattr(simulator.time, "sleep", recorded.append)
    return recorded


def sample_measure():
    return simulator.make_measure(simulator.Machine("M-01"))


def test_retry_resends_the_same_measure_with_backoff(sleeps):
    client = ScriptedClient([503, httpx.ConnectError("réseau coupé"), 202])
    measure = sample_measure()
    simulator.send_with_retry(client, measure)

    assert len(client.posts) == 3
    assert all(p["message_id"] == measure["message_id"] for p in client.posts)
    assert all(p["seq"] == measure["seq"] for p in client.posts)
    assert sleeps == [0.5, 1.0]                      # backoff exponentiel


def test_backoff_is_capped_at_10_seconds(sleeps):
    client = ScriptedClient([503] * 7 + [202])
    simulator.send_with_retry(client, sample_measure())
    assert sleeps == [0.5, 1.0, 2.0, 4.0, 8.0, 10, 10]


@pytest.mark.parametrize("status", [401, 422])
def test_no_retry_on_4xx(sleeps, status):
    client = ScriptedClient([status])
    simulator.send_with_retry(client, sample_measure())
    assert len(client.posts) == 1
    assert sleeps == []


def test_no_send_when_stopping(sleeps):
    simulator.stop_event.set()
    client = ScriptedClient([])
    simulator.send_with_retry(client, sample_measure())
    assert client.posts == []


# ---------------------------------------------------------------- boucle d'une machine
def run_one_iteration(machine, monkeypatch):
    sent = []
    monkeypatch.setattr(simulator, "send_with_retry", lambda c, meas: sent.append(meas))
    monkeypatch.setattr(simulator.time, "sleep", lambda s: simulator.stop_event.set())
    simulator.run_machine(machine)
    return sent


@pytest.mark.parametrize("mode", ["stopped", "sensor_cut"])
def test_silent_modes_emit_nothing_and_seq_does_not_advance(monkeypatch, mode):
    m = _machine_in(mode)
    assert run_one_iteration(m, monkeypatch) == []
    assert m.seq == 0                                # pas de trou artificiel après la reprise


def test_normal_mode_emits_one_measure_per_iteration(monkeypatch):
    m = simulator.Machine("M-01")
    sent = run_one_iteration(m, monkeypatch)
    assert len(sent) == 1
    assert sent[0]["seq"] == 1
