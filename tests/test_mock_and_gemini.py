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


def test_default_gemini_model_is_not_deprecated_2_5_flash():
    assert settings.gemini_model != "gemini-2.5-flash"
    assert settings.gemini_model == "gemini-3.5-flash-lite"


def test_gemini_failure_falls_back_to_mock_with_clear_reason(monkeypatch):
    source_code = (Path(settings.project_root) / settings.target_file_rel).read_text(encoding="utf-8")
    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=500,
        latency_ms=200.0,
        error_type="ZeroDivisionError",
        traceback="ZeroDivisionError: float division by zero",
    )

    agent = RootCauseAgent(api_key="fake-key", mock_mode=False)

    def fail_gemini(*args, **kwargs):
        raise RuntimeError("429 Quota exceeded")

    monkeypatch.setattr(agent, "_call_gemini", fail_gemini)
    proposal = agent.propose_patch(event, settings.target_file_rel, source_code)

    assert proposal.mode == "mock"
    assert proposal.fallback_reason is not None
    assert "429 Quota exceeded" in proposal.fallback_reason

