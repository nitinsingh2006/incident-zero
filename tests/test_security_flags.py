from fastapi.testclient import TestClient

from incident_zero.config import settings
from incident_zero.main import app

client = TestClient(app)


def test_ingest_requires_api_key(monkeypatch):
    monkeypatch.setattr(settings, "ingest_api_key", "test-ingest-secret")
    payload = {
        "endpoint": "/checkout",
        "method": "POST",
        "status_code": 200,
        "latency_ms": 30.0,
    }

    missing = client.post("/ingest", json=payload)
    assert missing.status_code == 401

    wrong = client.post("/ingest", json=payload, headers={"X-API-Key": "wrong-key"})
    assert wrong.status_code == 401

    valid = client.post("/ingest", json=payload, headers={"X-API-Key": "test-ingest-secret"})
    assert valid.status_code == 200
    assert valid.json()["status"] == "healthy"


def test_demo_endpoints_disabled_when_flag_is_false(monkeypatch):
    monkeypatch.setattr(settings, "enable_demo_endpoints", False)

    assert client.post("/demo/trigger-healthy").status_code == 403
    assert client.post("/demo/trigger-bug").status_code == 403
    assert client.post("/demo/reset").status_code == 403
