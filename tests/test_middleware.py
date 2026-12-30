import time
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient

from incident_zero.config import settings
from incident_zero.middleware import IncidentCaptureMiddleware
from incident_zero.models import LogEvent


def test_middleware_captures_real_exception_traceback_and_latency_in_background():
    captured: list[LogEvent] = []
    app = FastAPI()
    app.add_middleware(IncidentCaptureMiddleware, on_event=captured.append)

    @app.post("/boom")
    def boom(payload: dict):
        return {"val": 1 / payload["x"]}

    client = TestClient(app, raise_server_exceptions=False)
    res = client.post("/boom", json={"x": 0})
    assert res.status_code == 500

    deadline = time.time() + 2.0
    while not captured and time.time() < deadline:
        time.sleep(0.02)

    assert len(captured) == 1
    ev = captured[0]
    assert ev.endpoint == "/boom"
    assert ev.method == "POST"
    assert ev.status_code == 500
    assert ev.error_type == "ZeroDivisionError"
    assert ev.traceback is not None and "ZeroDivisionError" in ev.traceback
    assert ev.latency_ms >= 0.0
    assert ev.request_payload == {"x": 0}


def test_main_has_no_hardcoded_traceback():
    main_src = (Path(settings.project_root) / "src/incident_zero/main.py").read_text(encoding="utf-8")
    assert "Traceback (most recent call last):" not in main_src
