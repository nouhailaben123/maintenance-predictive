"""Tests du storage-service : analyse des messages et règles d'acquittement."""
import json

import psycopg
import pytest

import main

MEASURE = {
    "message_id": "b1c9e0f2-7a4d-4c1e-9b3a-5d2f8e6a1c07",
    "machine_id": "M-07",
    "seq": 1842,
    "timestamp": "2026-11-20T10:15:00Z",
    "status": "running",
    "values": {"temperature_c": 71.4, "vibration_mms": 3.8, "power_kw": 22.6, "rpm": 2980},
}
HEALTH = {
    "event_id": "4e7a2b90-31c5-4d8f-a6e1-0b9c7d5f2a38",
    "machine_id": "M-07",
    "window_end": "2026-11-20T10:15:00Z",
    "health_score": 62,
    "state": "WARN",
    "reasons": ["vibration_zscore>3"],
    "samples": 60,
}


class FakeMethod:
    delivery_tag = 7


class FakeChannel:
    def __init__(self):
        self.acks = []
        self.nacks = []

    def basic_ack(self, tag):
        self.acks.append(tag)

    def basic_nack(self, tag, requeue=True):
        self.nacks.append((tag, requeue))


class FakeDb:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def execute(self, sql, params):
        if self.error:
            raise self.error
        self.calls.append((sql, params))


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Pas de vraie pause, et la « reconnexion » rend une base saine."""
    monkeypatch.setattr(main.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(main, "connect_db", lambda: FakeDb())


def deliver(handler_name, body, db):
    """Remet un message au handler et renvoie le canal (acks et nacks enregistrés)."""
    handlers = {
        "measures": main.make_handler("measures", main.parse_measure, main.MEASURE_SQL),
        "health": main.make_handler("health", main.parse_health, main.HEALTH_SQL),
    }
    main.db = db
    channel = FakeChannel()
    if not isinstance(body, bytes):
        body = json.dumps(body).encode()
    handlers[handler_name](channel, FakeMethod(), None, body)
    return channel


def test_parse_measure_keeps_column_order():
    row = main.parse_measure(MEASURE)
    assert row == (MEASURE["message_id"], "M-07", 1842, "2026-11-20T10:15:00Z",
                   "running", 71.4, 3.8, 22.6, 2980)


def test_parse_health():
    row = main.parse_health(HEALTH)
    assert row[0] == HEALTH["event_id"]
    assert row[2] == "WARN"
    assert row[3] == 62
    assert row[4].obj == ["vibration_zscore>3"]
    assert row[5] == 60


def test_sql_ignores_duplicates():
    assert "ON CONFLICT (message_id) DO NOTHING" in main.MEASURE_SQL
    assert "ON CONFLICT (event_id) DO NOTHING" in main.HEALTH_SQL


def test_valid_measure_is_inserted_then_acked():
    db = FakeDb()
    channel = deliver("measures", MEASURE, db)
    assert len(db.calls) == 1
    assert db.calls[0][1][0] == MEASURE["message_id"]
    assert channel.acks == [7]
    assert channel.nacks == []


def test_valid_health_event_is_inserted_then_acked():
    db = FakeDb()
    channel = deliver("health", HEALTH, db)
    assert len(db.calls) == 1
    assert db.calls[0][1][0] == HEALTH["event_id"]
    assert channel.acks == [7]


@pytest.mark.parametrize("body", [
    b"not json",
    b"",
    {"hello": "world"},
    {k: v for k, v in MEASURE.items() if k != "values"},
])
def test_invalid_measure_goes_to_dead_letter_queue(body):
    db = FakeDb()
    channel = deliver("measures", body, db)
    assert channel.nacks == [(7, False)]   # nack sans remise en file : va dans q.dead
    assert channel.acks == []
    assert db.calls == []


def test_invalid_health_score_goes_to_dead_letter_queue():
    db = FakeDb()
    channel = deliver("health", {**HEALTH, "health_score": "abc"}, db)
    assert channel.nacks == [(7, False)]
    assert db.calls == []


def test_database_down_keeps_the_message_in_the_queue():
    db = FakeDb(error=psycopg.OperationalError("connection lost"))
    channel = deliver("measures", MEASURE, db)
    assert channel.acks == []              # pas d'ack : aucune perte
    assert channel.nacks == [(7, True)]    # remis en file
    assert main.db is not db               # le service s'est reconnecté


def test_data_refused_by_the_database_goes_to_dead_letter_queue():
    db = FakeDb(error=psycopg.errors.DataError("value out of range"))
    channel = deliver("measures", MEASURE, db)
    assert channel.nacks == [(7, False)]
    assert channel.acks == []
