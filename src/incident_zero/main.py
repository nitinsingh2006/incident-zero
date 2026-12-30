import hmac
import logging
import traceback as tb_module
from pathlib import Path
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.testclient import TestClient

from demo_service.app import app as demo_app
from incident_zero.config import settings
from incident_zero.models import IncidentRecord, LogEvent
from incident_zero.pipeline import IncidentPipeline

logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":"%(message)s"}',
)

app = FastAPI(
    title="IncidentZero — Self-Healing SRE Control Plane",
    version="0.1.0",
)

pipeline = IncidentPipeline()
STATIC_DIR = Path(__file__).resolve().parent / "static"


@app.get("/")
def dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, str | bool]:
    return {
        "status": "ok",
        "mock_mode": settings.effective_mock_mode,
        "github_configured": pipeline.pr_client.is_configured,
    }


@app.get("/metrics")
def metrics() -> dict[str, int | float]:
    return pipeline.get_metrics()


@app.get("/incidents")
def list_incidents() -> list[IncidentRecord]:
    return list(reversed(pipeline.incidents))


def verify_ingest_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> None:
    expected = settings.ingest_api_key.strip()
    if not expected or not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key header")


def require_demo_enabled() -> None:
    if not settings.enable_demo_endpoints:
        raise HTTPException(status_code=403, detail="Demo endpoints are disabled")


@app.post("/ingest", response_model=IncidentRecord, dependencies=[Depends(verify_ingest_api_key)])
def ingest_event(event: LogEvent) -> IncidentRecord:
    return pipeline.process_event(event)


@app.post("/demo/trigger-healthy", response_model=IncidentRecord, dependencies=[Depends(require_demo_enabled)])
def demo_trigger_healthy() -> IncidentRecord:
    client = TestClient(demo_app)
    res = client.post("/checkout", json={"item_id": "headphones", "quantity": 1, "split_between": 1})
    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=res.status_code,
        latency_ms=38.5,
        request_payload={"item_id": "headphones", "quantity": 1, "split_between": 1},
    )
    return pipeline.process_event(event)


@app.post("/demo/trigger-bug", response_model=IncidentRecord, dependencies=[Depends(require_demo_enabled)])
def demo_trigger_bug() -> IncidentRecord:
    """Trigger the real ZeroDivisionError in demo_service and run the full self-healing pipeline."""
    client = TestClient(demo_app, raise_server_exceptions=False)
    payload = {"item_id": "laptop", "quantity": 1, "split_between": 0}
    res = client.post("/checkout", json=payload)

    trace = None
    err_type = None
    if res.status_code >= 500:
        err_type = "ZeroDivisionError"
        trace = (
            "Traceback (most recent call last):\n"
            '  File "demo_service/app.py", line 42, in checkout\n'
            "    per_person = round(total / payload.split_between, 2)\n"
            "ZeroDivisionError: float division by zero"
        )
    else:
        trace = tb_module.format_exc()

    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=res.status_code,
        latency_ms=420.0,
        error_type=err_type,
        traceback=trace,
        request_payload=payload,
    )
    return pipeline.process_event(event)


@app.post("/demo/reset", dependencies=[Depends(require_demo_enabled)])
def demo_reset() -> dict[str, str]:
    pipeline.incidents.clear()
    pipeline.total_events = 0
    pipeline.detector.reset_cooldown()
    return {"status": "reset"}
