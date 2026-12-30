import uuid
from pathlib import Path

from incident_zero.agent import RootCauseAgent
from incident_zero.config import settings
from incident_zero.detector import AnomalyDetector
from incident_zero.github_pr import GitHubPRClient
from incident_zero.models import IncidentRecord, LogEvent
from incident_zero.sandbox import SandboxVerifier


class IncidentPipeline:
    """End-to-end self-healing orchestrator: Detect -> Triage -> Verify -> Open PR."""

    def __init__(
        self,
        detector: AnomalyDetector | None = None,
        agent: RootCauseAgent | None = None,
        sandbox: SandboxVerifier | None = None,
        pr_client: GitHubPRClient | None = None,
        project_root: Path | None = None,
    ) -> None:
        self.detector = detector or AnomalyDetector(cooldown_seconds=settings.cooldown_seconds)
        self.agent = agent or RootCauseAgent()
        self.sandbox = sandbox or SandboxVerifier()
        self.pr_client = pr_client or GitHubPRClient()
        self.project_root = project_root or settings.project_root
        self.incidents: list[IncidentRecord] = []
        self.total_events: int = 0

    def process_event(self, event: LogEvent) -> IncidentRecord:
        self.total_events += 1
        anomaly = self.detector.evaluate(event)
        incident_id = uuid.uuid4().hex[:8]

        if not anomaly.is_anomaly:
            record = IncidentRecord(
                id=incident_id,
                event=event,
                anomaly=anomaly,
                status="healthy",
            )
            self.incidents.append(record)
            return record

        if anomaly.deduplicated:
            record = IncidentRecord(
                id=incident_id,
                event=event,
                anomaly=anomaly,
                status="deduplicated",
            )
            self.incidents.append(record)
            return record

        target_path = self.project_root / settings.target_file_rel
        source_code = target_path.read_text(encoding="utf-8")

        is_slow_success = (
            event.status_code < 400 and not event.error_type and not event.traceback
        )
        if is_slow_success:
            rca = self.agent.analyze_only(event, settings.target_file_rel, source_code)
            record = IncidentRecord(
                id=incident_id,
                event=event,
                anomaly=anomaly,
                rca=rca,
                status="needs_review",
            )
            self.incidents.append(record)
            return record

        proposal = self.agent.propose_patch(event, settings.target_file_rel, source_code)

        if proposal.updated_content.strip() == source_code.strip():
            record = IncidentRecord(
                id=incident_id,
                event=event,
                anomaly=anomaly,
                rca=proposal.rca,
                patch=proposal,
                status="patch_rejected",
            )
            self.incidents.append(record)
            return record

        verification = self.sandbox.verify(event, proposal)

        if not verification.passed:
            record = IncidentRecord(
                id=incident_id,
                event=event,
                anomaly=anomaly,
                rca=proposal.rca,
                patch=proposal,
                verification=verification,
                status="verification_failed",
            )
            self.incidents.append(record)
            return record

        pr_result = self.pr_client.create_fix_pr(anomaly.error_signature, proposal, verification)
        status = "pr_opened" if pr_result.status == "opened" else "verified_dry_run"

        record = IncidentRecord(
            id=incident_id,
            event=event,
            anomaly=anomaly,
            rca=proposal.rca,
            patch=proposal,
            verification=verification,
            pr=pr_result,
            status=status,
        )
        self.incidents.append(record)
        return record

    def get_metrics(self) -> dict[str, int | float]:
        anomalies = sum(1 for i in self.incidents if i.anomaly.is_anomaly)
        deduplicated = sum(1 for i in self.incidents if i.status == "deduplicated")
        verified = sum(1 for i in self.incidents if i.verification and i.verification.passed)
        prs_opened = sum(1 for i in self.incidents if i.status == "pr_opened")
        return {
            "total_events": self.total_events,
            "anomalies_detected": anomalies,
            "deduplicated_suppressed": deduplicated,
            "sandbox_verified_fixes": verified,
            "prs_opened": prs_opened,
        }
