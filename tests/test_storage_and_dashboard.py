from pathlib import Path

from incident_zero.config import settings
from incident_zero.detector import AnomalyDetector
from incident_zero.models import LogEvent
from incident_zero.pipeline import IncidentPipeline
from incident_zero.storage import IncidentStore


def test_incidents_persist_in_sqlite_across_pipeline_instances(tmp_path):
    db_path = tmp_path / "incidents.db"
    p1 = IncidentPipeline(
        detector=AnomalyDetector(cooldown_seconds=60),
        store=IncidentStore(db_path),
        project_root=Path(settings.project_root),
    )
    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=500,
        latency_ms=200.0,
        error_type="ZeroDivisionError",
        traceback="ZeroDivisionError: float division by zero",
        request_payload={"item_id": "laptop", "quantity": 1, "split_between": 0},
    )
    rec = p1.process_event(event)
    assert rec.patch is not None
    assert rec.patch.diff_text is not None
    assert "--- " in rec.patch.diff_text and "+++ " in rec.patch.diff_text

    # New pipeline instance reading from the same SQLite DB
    p2 = IncidentPipeline(
        detector=AnomalyDetector(cooldown_seconds=60),
        store=IncidentStore(db_path),
        project_root=Path(settings.project_root),
    )
    loaded = p2.list_incidents()
    assert len(loaded) == 1
    assert loaded[0].id == rec.id
    assert loaded[0].patch is not None
    assert loaded[0].patch.diff_text == rec.patch.diff_text
    assert p2.get_metrics()["total_events"] == 1


def test_dashboard_renders_rca_diff_test_output_and_status():
    html = (Path(settings.project_root) / "src/incident_zero/static/index.html").read_text(encoding="utf-8")
    assert "diff_text" in html
    assert "pytest_output" in html
    assert "root_cause" in html
    assert "fallback_reason" in html
    assert "inc.status" in html
