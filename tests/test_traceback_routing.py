from pathlib import Path

from incident_zero.config import settings
from incident_zero.detector import AnomalyDetector
from incident_zero.models import LogEvent
from incident_zero.pipeline import IncidentPipeline


def test_picks_file_from_traceback_inside_service_dir():
    pipeline = IncidentPipeline(
        detector=AnomalyDetector(cooldown_seconds=60),
        project_root=Path(settings.project_root),
    )
    tb = (
        "Traceback (most recent call last):\n"
        '  File "/usr/lib/python3.12/site-packages/starlette/routing.py", line 10, in app\n'
        '  File "demo_service/app.py", line 25, in checkout\n'
        '  File "demo_service/pricing.py", line 12, in lookup_item_price\n'
        "KeyError: 'unknown_gadget'\n"
    )
    assert pipeline._resolve_target_file(tb) == "demo_service/pricing.py"


def test_ignores_traceback_paths_outside_service_dir():
    pipeline = IncidentPipeline(
        detector=AnomalyDetector(cooldown_seconds=60),
        project_root=Path(settings.project_root),
    )
    tb = (
        "Traceback (most recent call last):\n"
        '  File "/etc/passwd", line 1, in <module>\n'
        '  File "src/incident_zero/main.py", line 10, in ingest\n'
        "RuntimeError: boom\n"
    )
    assert pipeline._resolve_target_file(tb) == settings.target_file_rel


def test_fixes_second_bug_in_pricing_module():
    pipeline = IncidentPipeline(
        detector=AnomalyDetector(cooldown_seconds=60),
        project_root=Path(settings.project_root),
    )
    tb = (
        "Traceback (most recent call last):\n"
        '  File "demo_service/app.py", line 35, in checkout\n'
        '  File "demo_service/pricing.py", line 14, in lookup_item_price\n'
        "    return CATALOG[item_id]\n"
        "KeyError: 'unknown_gadget'\n"
    )
    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=500,
        latency_ms=120.0,
        error_type="KeyError",
        traceback=tb,
        request_payload={"item_id": "unknown_gadget", "quantity": 1, "split_between": 1},
    )
    record = pipeline.process_event(event)
    assert record.patch is not None
    assert record.patch.file_path == "demo_service/pricing.py"
    assert record.verification is not None
    assert record.verification.passed is True
    assert record.verification.replay_status_code == 404
    assert record.status in {"verified_dry_run", "pr_opened"}
