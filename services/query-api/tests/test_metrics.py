"""Tests de GET /metrics (Prometheus) de la query-api."""
import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

import main

client = TestClient(main.app)


def requests_count(route, status, method="GET"):
    value = REGISTRY.get_sample_value(
        "queryapi_requests_total", {"method": method, "route": route, "status": status})
    return value or 0.0


@pytest.fixture
def fake_db(monkeypatch):
    monkeypatch.setattr(main, "query", lambda sql, params=(): [{"?column?": 1}] if "FROM machines" in sql else [])


def test_metrics_endpoint_is_exposed():
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    assert "queryapi_requests_total" in resp.text
    assert "queryapi_request_seconds" in resp.text


def test_requests_are_counted_by_route_and_status():
    before = requests_count("/healthz", "200")
    client.get("/healthz")
    assert requests_count("/healthz", "200") == before + 1


def test_route_label_is_the_template_not_the_machine_id(fake_db):
    before = requests_count("/machines/{machine_id}/measurements", "200")
    client.get("/machines/M-01/measurements")
    client.get("/machines/M-02/measurements")
    assert requests_count("/machines/{machine_id}/measurements", "200") == before + 2


def test_validation_errors_are_counted_with_their_status(fake_db):
    before = requests_count("/machines/{machine_id}/measurements", "422")
    client.get("/machines/M-01/measurements?limit=0")
    assert requests_count("/machines/{machine_id}/measurements", "422") == before + 1


def test_unknown_paths_share_one_label():
    before = requests_count("unmatched", "404")
    client.get("/does-not-exist-1")
    client.get("/does-not-exist-2")
    assert requests_count("unmatched", "404") == before + 2


def test_the_metrics_route_does_not_count_itself():
    client.get("/metrics")
    assert requests_count("/metrics", "200") == 0.0
