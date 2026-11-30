"""Tests de l'ingestion : aucun RabbitMQ réel, l'exchange est remplacé par un faux."""
import asyncio
import json
import uuid

import pytest
from fastapi.testclient import TestClient

import main

HEADERS = {"X-API-Key": main.API_KEY}


class FakeExchange:
    def __init__(self):
        self.published = []          # liste de (message, routing_key)

    async def publish(self, message, routing_key):
        self.published.append((message, routing_key))


@pytest.fixture
def exchange(monkeypatch):
    ex = FakeExchange()

    async def fake_get_exchange():
        return ex

    monkeypatch.setattr(main, "get_exchange", fake_get_exchange)
    return ex


@pytest.fixture
def client():
    return TestClient(main.app)


def valid_measure(**changes):
    m = {
        "message_id": str(uuid.uuid4()),
        "machine_id": "M-01",
        "seq": 1,
        "timestamp": "2026-11-29T10:15:00Z",
        "status": "running",
        "values": {"temperature_c": 71.4, "vibration_mms": 3.8,
                   "power_kw": 22.6, "rpm": 2980},
    }
    m.update(changes)
    return m


# ---------- santé et authentification ----------

def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_401_without_key(client, exchange):
    r = client.post("/measures", json=valid_measure())
    assert r.status_code == 401
    assert exchange.published == []


def test_401_with_wrong_key(client, exchange):
    r = client.post("/measures", json=valid_measure(), headers={"X-API-Key": "mauvaise"})
    assert r.status_code == 401
    assert exchange.published == []


def test_401_on_batch_without_key(client, exchange):
    r = client.post("/measures/batch", json={"measures": [valid_measure()]})
    assert r.status_code == 401
    assert exchange.published == []


# ---------- cas nominal ----------

def test_202_valid_measure(client, exchange):
    m = valid_measure()
    r = client.post("/measures", json=m, headers=HEADERS)
    assert r.status_code == 202
    assert r.json() == {"status": "accepted", "message_id": m["message_id"]}
    assert len(exchange.published) == 1


def test_published_message_is_correct(client, exchange):
    m = valid_measure(machine_id="M-07")
    client.post("/measures", json=m, headers=HEADERS)
    message, routing_key = exchange.published[0]
    assert routing_key == "M-07"                          # routing_key = machine_id
    assert message.message_id == m["message_id"]          # message_id conservé
    assert int(message.delivery_mode) == 2                # message persistant
    assert json.loads(message.body)["message_id"] == m["message_id"]


def test_timestamp_with_offset_is_accepted(client, exchange):
    r = client.post("/measures", json=valid_measure(timestamp="2026-11-29T11:15:00+01:00"),
                    headers=HEADERS)
    assert r.status_code == 202


def test_batch_publishes_every_measure(client, exchange):
    batch = {"measures": [valid_measure(seq=i) for i in range(3)]}
    r = client.post("/measures/batch", json=batch, headers=HEADERS)
    assert r.status_code == 202
    assert r.json() == {"status": "accepted", "count": 3}
    assert len(exchange.published) == 3


# ---------- validation : 422 et rien dans RabbitMQ ----------

INVALID = {
    "timestamp sans fuseau": {"timestamp": "2026-11-29T10:15:00"},
    "statut inconnu": {"status": "broken"},
    "seq négatif": {"seq": -1},
    "uuid invalide": {"message_id": "pas-un-uuid"},
    "machine_id vide": {"machine_id": ""},
    "champ values absent": {"values": None},
    "température hors bornes": {"values": {"temperature_c": 9999, "vibration_mms": 3.8,
                                           "power_kw": 22.6, "rpm": 2980}},
    "vibration négative": {"values": {"temperature_c": 70, "vibration_mms": -1,
                                      "power_kw": 22.6, "rpm": 2980}},
}


@pytest.mark.parametrize("changes", INVALID.values(), ids=INVALID.keys())
def test_422_invalid_measure(client, exchange, changes):
    m = valid_measure(**changes)
    if m.get("values") is None:
        del m["values"]
    r = client.post("/measures", json=m, headers=HEADERS)
    assert r.status_code == 422
    assert exchange.published == []


def test_422_empty_batch(client, exchange):
    r = client.post("/measures/batch", json={"measures": []}, headers=HEADERS)
    assert r.status_code == 422
    assert exchange.published == []


def test_422_batch_too_large(client, exchange):
    batch = {"measures": [valid_measure(seq=i) for i in range(501)]}
    r = client.post("/measures/batch", json=batch, headers=HEADERS)
    assert r.status_code == 422
    assert exchange.published == []


def test_batch_with_one_invalid_item_publishes_nothing(client, exchange):
    batch = {"measures": [valid_measure(seq=1), valid_measure(seq=-5)]}
    r = client.post("/measures/batch", json=batch, headers=HEADERS)
    assert r.status_code == 422
    assert exchange.published == []


# ---------- 503 : RabbitMQ indisponible ----------

def test_503_when_broker_unavailable(client, monkeypatch):
    resets = []

    async def broken_get_exchange():
        raise ConnectionError("rabbitmq arrêté")

    async def fake_reset():
        resets.append(1)

    monkeypatch.setattr(main, "get_exchange", broken_get_exchange)
    monkeypatch.setattr(main, "reset_connection", fake_reset)

    r = client.post("/measures", json=valid_measure(), headers=HEADERS)
    assert r.status_code == 503
    assert resets == [1]                  # la connexion est réinitialisée


def test_503_when_publish_confirm_times_out(client, monkeypatch):
    class TimeoutExchange:
        async def publish(self, message, routing_key):
            raise asyncio.TimeoutError()

    async def fake_get_exchange():
        return TimeoutExchange()

    async def fake_reset():
        pass

    monkeypatch.setattr(main, "get_exchange", fake_get_exchange)
    monkeypatch.setattr(main, "reset_connection", fake_reset)

    r = client.post("/measures", json=valid_measure(), headers=HEADERS)
    assert r.status_code == 503           # jamais de 202 sans confirmation du broker


def test_503_on_batch_when_broker_unavailable(client, monkeypatch):
    async def broken_get_exchange():
        raise ConnectionError("rabbitmq arrêté")

    async def fake_reset():
        pass

    monkeypatch.setattr(main, "get_exchange", broken_get_exchange)
    monkeypatch.setattr(main, "reset_connection", fake_reset)

    r = client.post("/measures/batch", json={"measures": [valid_measure()]}, headers=HEADERS)
    assert r.status_code == 503
