import difflib
import re
import uuid
from pathlib import Path

from incident_zero.agent import RootCauseAgent
from incident_zero.config import settings
from incident_zero.detector import AnomalyDetector
from incident_zero.github_pr import GitHubPRClient
from incident_zero.models import IncidentRecord, LogEvent
from incident_zero.sandbox import SandboxVerifier
from incident_zero.storage import IncidentStore


class IncidentPipeline:
    """End-to-end self-healing orchestrator: Detect -> Triage -> Verify -> Open PR."""

    def __init__(
        self,
        detector: AnomalyDetector | None = None,
        agent: RootCauseAgent | None = None,
        sandbox: SandboxVerifier | None = None,
        pr_client: GitHubPRClient | None = None,
        project_root: Path | None = None,
        target_service_dir: str | None = None,
        default_target_file: str | None = None,
        store: IncidentStore | None = None,
    ) -> None:
        self.detector = detector or AnomalyDetector(cooldown_seconds=settings.cooldown_seconds)
        self.agent = agent or RootCauseAgent()
        self.sandbox = sandbox or SandboxVerifier()
        self.pr_client = pr_client or GitHubPRClient()
        self.project_root = project_root or settings.project_root
        self.target_service_dir = target_service_dir or settings.target_service_dir
        self.default_target_file = default_target_file or settings.target_file_rel
        self.store = store or IncidentStore(self.project_root / settings.sqlite_db_path)

    def _resolve_target_file(self, traceback_text: str | None) -> str:
        """Pick the innermost file from the traceback inside the configured service folder."""
        if traceback_text:
            service_root = (self.project_root / self.target_service_dir).resolve()
            matches = re.findall(r'File "([^"]+)"', traceback_text)
            for raw_path in reversed(matches):
                candidate = Path(raw_path)
                if not candidate.is_absolute():
                    candidate = self.project_root / candidate
                try:
                    resolved = candidate.resolve()
                except OSError:
                    continue
                if resolved.is_file() and (resolved == service_root or service_root in resolved.parents):
                    return resolved.relative_to(self.project_root.resolve()).as_posix()
        return self.default_target_file

    def _save_and_return(self, record: IncidentRecord) -> IncidentRecord:
        self.store.save(record)
        return record

    def list_incidents(self) -> list[IncidentRecord]:
        return self.store.list_all()

    def clear(self) -> None:
        self.store.clear()
        self.detector.reset_cooldown()

    def process_event(self, event: LogEvent) -> IncidentRecord:
        anomaly = self.detector.evaluate(event)
        incident_id = uuid.uuid4().hex[:8]

        if not anomaly.is_anomaly:
            return self._save_and_return(
                IncidentRecord(
                    id=incident_id,
                    event=event,
                    anomaly=anomaly,
                    status="healthy",
                )
            )

        if anomaly.deduplicated:
            return self._save_and_return(
                IncidentRecord(
                    id=incident_id,
                    event=event,
                    anomaly=anomaly,
                    status="deduplicated",
                )
            )

        target_file_rel = self._resolve_target_file(event.traceback)
        target_path = self.project_root / target_file_rel
        source_code = target_path.read_text(encoding="utf-8")

        is_slow_success = (
            event.status_code < 400 and not event.error_type and not event.traceback
        )
        if is_slow_success:
            rca = self.agent.analyze_only(event, target_file_rel, source_code)
            return self._save_and_return(
                IncidentRecord(
                    id=incident_id,
                    event=event,
                    anomaly=anomaly,
                    rca=rca,
                    status="needs_review",
                )
            )

        proposal = self.agent.propose_patch(event, target_file_rel, source_code)
        if proposal.patch_available and proposal.updated_content != source_code:
            proposal.diff_text = "".join(
                difflib.unified_diff(
                    source_code.splitlines(keepends=True),
                    proposal.updated_content.splitlines(keepends=True),
                    fromfile=f"a/{target_file_rel}",
                    tofile=f"b/{target_file_rel}",
                )
            )

        if not proposal.patch_available:
            return self._save_and_return(
                IncidentRecord(
                    id=incident_id,
                    event=event,
                    anomaly=anomaly,
                    rca=proposal.rca,
                    patch=proposal,
                    status="no_fix_available",
                )
            )

        if proposal.updated_content.strip() == source_code.strip():
            return self._save_and_return(
                IncidentRecord(
                    id=incident_id,
                    event=event,
                    anomaly=anomaly,
                    rca=proposal.rca,
                    patch=proposal,
                    status="patch_rejected",
                )
            )

        verification = self.sandbox.verify(event, proposal)

        if not verification.passed:
            return self._save_and_return(
                IncidentRecord(
                    id=incident_id,
                    event=event,
                    anomaly=anomaly,
                    rca=proposal.rca,
                    patch=proposal,
                    verification=verification,
                    status="verification_failed",
                )
            )

        pr_result = self.pr_client.create_fix_pr(anomaly.error_signature, proposal, verification)
        if pr_result.status == "opened":
            status = "pr_opened"
        elif pr_result.status == "error":
            status = "pr_failed"
        else:
            status = "verified_dry_run"

        return self._save_and_return(
            IncidentRecord(
                id=incident_id,
                event=event,
                anomaly=anomaly,
                rca=proposal.rca,
                patch=proposal,
                verification=verification,
                pr=pr_result,
                status=status,
            )
        )

    def get_metrics(self) -> dict[str, int | float]:
        incidents = self.store.list_all()
        anomalies = sum(1 for i in incidents if i.anomaly.is_anomaly)
        deduplicated = sum(1 for i in incidents if i.status == "deduplicated")
        verified = sum(1 for i in incidents if i.verification and i.verification.passed)
        prs_opened = sum(1 for i in incidents if i.status == "pr_opened")
        return {
            "total_events": len(incidents),
            "anomalies_detected": anomalies,
            "deduplicated_suppressed": deduplicated,
            "sandbox_verified_fixes": verified,
            "prs_opened": prs_opened,
        }
