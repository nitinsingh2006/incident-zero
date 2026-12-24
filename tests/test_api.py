from fastapi.testclient import TestClient

from incident_zero.main import app

client = TestClient(app)


def test_health_endpoint():
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"


def test_end_to_end_demo_flow():
    client.post("/demo/reset")

    healthy = client.post("/demo/trigger-healthy")
    assert healthy.status_code == 200
    assert healthy.json()["status"] == "healthy"

    bug_first = client.post("/demo/trigger-bug")
    assert bug_first.status_code == 200
    first_data = bug_first.json()
    assert first_data["anomaly"]["is_anomaly"] is True
    assert first_data["verification"]["passed"] is True
    assert first_data["verification"]["replay_status_code"] == 400
    assert first_data["status"] in {"verified_dry_run", "pr_opened"}

    bug_second = client.post("/demo/trigger-bug")
    assert bug_second.status_code == 200
    assert bug_second.json()["status"] == "deduplicated"

    metrics = client.get("/metrics").json()
    assert metrics["total_events"] == 3
    assert metrics["anomalies_detected"] == 2
    assert metrics["deduplicated_suppressed"] == 1
    assert metrics["sandbox_verified_fixes"] == 1
