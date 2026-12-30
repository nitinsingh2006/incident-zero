from pathlib import Path

from incident_zero.agent import RootCauseAgent
from incident_zero.config import settings
from incident_zero.detector import AnomalyDetector
from incident_zero.models import LogEvent
from incident_zero.pipeline import IncidentPipeline


def test_mock_mode_returns_no_fix_available_for_unknown_error():
    source_code = (Path(settings.project_root) / settings.target_file_rel).read_text(encoding="utf-8")
    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=500,
        latency_ms=150.0,
        error_type="AttributeError",
        traceback="AttributeError: 'NoneType' object has no attribute 'foo'",
    )

    agent = RootCauseAgent(mock_mode=True)
    proposal = agent.propose_patch(event, settings.target_file_rel, source_code)
    assert proposal.patch_available is False
    assert "no fix available" in proposal.rca.fix_summary.lower()
    assert proposal.rca.confidence == 0.0
    assert proposal.updated_content == source_code

    pipeline = IncidentPipeline(
        detector=AnomalyDetector(cooldown_seconds=60),
        agent=agent,
        project_root=Path(settings.project_root),
    )
    record = pipeline.process_event(event)
    assert record.status == "no_fix_available"
    assert record.verification is None
    assert record.pr is None
