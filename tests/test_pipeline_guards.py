from pathlib import Path

from incident_zero.config import settings
from incident_zero.detector import AnomalyDetector
from incident_zero.models import LogEvent, PatchProposal, RCAReport
from incident_zero.pipeline import IncidentPipeline


class _NoOpAgent:
    def propose_patch(self, event: LogEvent, file_path: str, source_code: str) -> PatchProposal:
        return PatchProposal(
            file_path=file_path,
            updated_content=source_code,
            rca=RCAReport(
                root_cause="No-op test",
                severity="low",
                affected_file=file_path,
                fix_summary="No changes made",
                confidence=0.5,
            ),
            mode="mock",
        )

    def analyze_only(self, event: LogEvent, file_path: str, source_code: str) -> RCAReport:
        return RCAReport(
            root_cause="Slow database or computation",
            severity="medium",
            affected_file=file_path,
            fix_summary="Profile endpoint latency",
            confidence=0.7,
        )


def test_rejects_no_op_patch():
    pipeline = IncidentPipeline(
        detector=AnomalyDetector(cooldown_seconds=60),
        agent=_NoOpAgent(),  # type: ignore[arg-type]
        project_root=Path(settings.project_root),
    )
    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=500,
        latency_ms=300.0,
        error_type="RuntimeError",
    )
    record = pipeline.process_event(event)
    assert record.status == "patch_rejected"
    assert record.verification is None
    assert record.pr is None


def test_slow_successful_request_becomes_needs_review():
    pipeline = IncidentPipeline(
        detector=AnomalyDetector(cooldown_seconds=60),
        agent=_NoOpAgent(),  # type: ignore[arg-type]
        project_root=Path(settings.project_root),
    )
    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=200,
        latency_ms=2500.0,
    )
    record = pipeline.process_event(event)
    assert record.anomaly.is_anomaly is True
    assert record.status == "needs_review"
    assert record.rca is not None
    assert record.patch is None
    assert record.verification is None
    assert record.pr is None
