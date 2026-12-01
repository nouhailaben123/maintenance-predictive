"""Tests de la query-api : la base est remplacée par des lignes prévues d'avance."""
from datetime import datetime, timezone

import psycopg
import pytest
from fastapi.testclient import TestClient

import main

client = TestClient(main.app)

T1 = datetime(2026, 11, 28, 0, 7, 8, tzinfo=timezone.utc)
T2 = datetime(2026, 11, 28, 0, 7, 9, tzinfo=timezone.utc)
MACHINE_EXISTS = [{"?column?": 1}]


@pytest.fixture
def fake_db(monkeypatch):
    """Remplace main.query : renvoie state['rows'] et mémorise les appels (sql, params)."""
    state = {"calls": [], "rows": []}

    def fake_query(sql, params=()):
        state["calls"].append((" ".join(sql.split()), params))
        rows = state["rows"]
        return rows(sql, params) if callable(rows) else rows

    monkeypatch.setattr(main, "query", fake_query)
    return state


def test_healthz():
    assert client.get("/healthz").json() == {"status": "ok"}


def test_machines_with_and_without_data(fake_db):
    fake_db["rows"] = [
        {"machine_id": "M-01", "type": "default", "status": "running", "m_timestamp": T2,
         "temperature_c": 70.5, "vibration_mms": 3.4, "power_kw": 21.8, "rpm": 2950.0,
         "state": "OK", "health_score": 100, "reasons": [], "window_end": T2},
        {"machine_id": "M-04", "type": "default", "status": None, "m_timestamp": None,
         "temperature_c": None, "vibration_mms": None, "power_kw": None, "rpm": None,
         "state": None, "health_score": None, "reasons": None, "window_end": None},
    ]
    resp = client.get("/machines")
    assert resp.status_code == 200
    body = resp.json()
    assert [m["machine_id"] for m in body] == ["M-01", "M-04"]
    assert body[0]["state"] == "OK"
    assert body[0]["health_score"] == 100
    assert body[0]["latest"]["temperature_c"] == 70.5
    # une machine sans donnée : state et latest valent null
    assert body[1]["state"] is None
    assert body[1]["latest"] is None


def test_measurements_unknown_machine_is_404(fake_db):
    fake_db["rows"] = []
    resp = client.get("/machines/M-99/measurements")
    assert resp.status_code == 404
    assert "M-99" in resp.json()["detail"]


def test_measurements_are_returned_oldest_first(fake_db):
    newest_first = [
        {"timestamp": T2, "temperature_c": 71.0, "vibration_mms": 3.3, "power_kw": 22.0, "rpm": 2990.0},
        {"timestamp": T1, "temperature_c": 70.0, "vibration_mms": 3.2, "power_kw": 21.9, "rpm": 2980.0},
    ]
    fake_db["rows"] = lambda sql, params: MACHINE_EXISTS if "FROM machines" in sql else newest_first
    resp = client.get("/machines/M-01/measurements?limit=5")
    assert resp.status_code == 200
    temps = [r["temperature_c"] for r in resp.json()]
    assert temps == [70.0, 71.0]
    assert fake_db["calls"][-1][1] == ("M-01", 5)


def test_measurements_default_limit_is_60(fake_db):
    fake_db["rows"] = lambda sql, params: MACHINE_EXISTS if "FROM machines" in sql else []
    client.get("/machines/M-01/measurements")
    assert fake_db["calls"][-1][1] == ("M-01", 60)


@pytest.mark.parametrize("limit", [0, -1, 1001])
def test_measurements_limit_is_validated(fake_db, limit):
    assert client.get(f"/machines/M-01/measurements?limit={limit}").status_code == 422


@pytest.mark.parametrize("minutes", [0, 1441])
def test_health_minutes_is_validated(fake_db, minutes):
    assert client.get(f"/machines/M-01/health?minutes={minutes}").status_code == 422


def test_health_returns_scores(fake_db):
    scores = [{"window_end": T1, "health_score": 96, "state": "OK"}]
    fake_db["rows"] = lambda sql, params: MACHINE_EXISTS if "FROM machines" in sql else scores
    resp = client.get("/machines/M-01/health")
    assert resp.status_code == 200
    assert resp.json()[0]["health_score"] == 96
    assert fake_db["calls"][-1][1] == ("M-01", 30)


def test_health_unknown_machine_is_404(fake_db):
    fake_db["rows"] = []
    assert client.get("/machines/M-99/health").status_code == 404


def test_alerts_without_filter(fake_db):
    fake_db["rows"] = []
    assert client.get("/alerts").json() == []
    sql, params = fake_db["calls"][-1]
    assert "WHERE" not in sql
    assert params == ()


def test_alerts_status_filter(fake_db):
    fake_db["rows"] = [{"id": 1, "machine_id": "M-01", "type": "temperature", "severity": "WARN",
                        "status": "active", "created_at": T1, "resolved_at": None}]
    resp = client.get("/alerts?status=active")
    assert resp.status_code == 200
    assert resp.json()[0]["status"] == "active"
    sql, params = fake_db["calls"][-1]
    assert "WHERE status = %s" in sql
    assert params == ("active",)


def test_database_down_returns_503(monkeypatch):
    def boom(**kwargs):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(psycopg, "connect", boom)
    resp = client.get("/machines")
    assert resp.status_code == 503
    assert resp.json()["detail"] == "database unavailable"


def test_cors_is_open_for_the_dashboard(fake_db):
    fake_db["rows"] = []
    origin = "http://localhost:8080"
    resp = client.get("/machines", headers={"Origin": origin})
    assert resp.headers["access-control-allow-origin"] in ("*", origin)


def test_session_is_read_only(monkeypatch):
    """La connexion exige default_transaction_read_only=on : aucune écriture possible."""
    captured = {}

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params=()):
            return self

        def fetchall(self):
            return []

    def fake_connect(**kwargs):
        captured.update(kwargs)
        return FakeConn()

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    assert main.query("SELECT 1") == []
    assert "default_transaction_read_only=on" in captured["options"]
