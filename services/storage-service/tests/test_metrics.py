"""Tests des métriques Prometheus du storage-service."""
import json
import types

import psycopg
import pytest
from prometheus_client import REGISTRY

import main

MEASURE = {
    "message_id": "b1c9e0f2-7a4d-4c1e-9b3a-5d2f8e6a1c07",
    "machine_id": "M-07",
    "seq": 1842,
    "timestamp": "2026-11-20T10:15:00Z",
    "status": "running",
    "values": {"temperature_c": 71.4, "vibration_mms": 3.8, "power_kw": 22.6, "rpm": 2980},
}


class FakeChannel:
    def basic_ack(self, tag):
        pass

    def basic_nack(self, tag, requeue=True):
        pass


class FakeDb:
    """execute() rend un curseur factice : rowcount vaut 1 (inséré) ou 0 (doublon ignoré)."""

    def __init__(self, rowcount=1, error=None):
        self.rowcount = rowcount
        self.error = error

    def execute(self, sql, params):
        if self.error:
            raise self.error
        return types.SimpleNamespace(rowcount=self.rowcount)


def counted(queue, outcome):
    return REGISTRY.get_sample_value(
        "storage_messages_total", {"queue": queue, "outcome": outcome}) or 0.0


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(main.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(main, "connect_db", lambda: FakeDb())


def deliver(body, db):
    main.db = db
    handler = main.make_handler("measures", main.parse_measure, main.MEASURE_SQL)
    method = types.SimpleNamespace(delivery_tag=1)
    handler(FakeChannel(), method, None, body if isinstance(body, bytes) else json.dumps(body).encode())


def test_stored_message_is_counted():
    before = counted("measures", "stored")
    deliver(MEASURE, FakeDb(rowcount=1))
    assert counted("measures", "stored") == before + 1


def test_duplicate_is_counted_apart_from_stored():
    stored, dup = counted("measures", "stored"), counted("measures", "duplicate")
    deliver(MEASURE, FakeDb(rowcount=0))
    assert counted("measures", "duplicate") == dup + 1
    assert counted("measures", "stored") == stored


def test_invalid_message_is_counted():
    before = counted("measures", "invalid")
    deliver(b"not json", FakeDb())
    assert counted("measures", "invalid") == before + 1


def test_database_down_is_counted():
    before = counted("measures", "db_down")
    deliver(MEASURE, FakeDb(error=psycopg.OperationalError("down")))
    assert counted("measures", "db_down") == before + 1


def test_data_refused_by_the_database_is_counted():
    before = counted("measures", "rejected")
    deliver(MEASURE, FakeDb(error=psycopg.errors.DataError("bad")))
    assert counted("measures", "rejected") == before + 1


def test_every_series_exists_from_the_start():
    for queue in ("measures", "health"):
        for outcome in ("stored", "duplicate", "invalid", "db_down", "rejected"):
            assert REGISTRY.get_sample_value(
                "storage_messages_total", {"queue": queue, "outcome": outcome}) is not None


def test_insert_duration_is_recorded():
    before = REGISTRY.get_sample_value("storage_insert_seconds_count", {"queue": "measures"}) or 0.0
    deliver(MEASURE, FakeDb())
    assert REGISTRY.get_sample_value("storage_insert_seconds_count", {"queue": "measures"}) == before + 1
