from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, Field


class LogEvent(BaseModel):
    endpoint: str
    method: str = "POST"
    status_code: int
    latency_ms: float = Field(ge=0.0)
    error_type: str | None = None
    traceback: str | None = None
    request_payload: dict[str, Any] | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AnomalyResult(BaseModel):
    is_anomaly: bool
    anomaly_score: float
    reason: str
    error_signature: str
    deduplicated: bool = False


class RCAReport(BaseModel):
    root_cause: str
    severity: Literal["low", "medium", "high", "critical"]
    affected_file: str
    fix_summary: str
    confidence: float = Field(ge=0.0, le=1.0)


class PatchProposal(BaseModel):
    file_path: str
    updated_content: str
    rca: RCAReport
    mode: Literal["gemini", "mock"] = "mock"
    patch_available: bool = True
    fallback_reason: str | None = None
    diff_text: str | None = None


class VerificationResult(BaseModel):
    passed: bool
    sandbox_mode: Literal["subprocess", "docker"]
    pytest_passed: bool
    pytest_output: str
    replay_status_code: int | None = None
    replay_passed: bool = False
    error_message: str | None = None


class PRResult(BaseModel):
    status: Literal["opened", "dry_run", "skipped", "error"]
    pr_url: str | None = None
    branch_name: str | None = None
    title: str
    dry_run: bool = True
    message: str = ""


class IncidentRecord(BaseModel):
    id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    event: LogEvent
    anomaly: AnomalyResult
    rca: RCAReport | None = None
    patch: PatchProposal | None = None
    verification: VerificationResult | None = None
    pr: PRResult | None = None
    status: Literal[
        "healthy",
        "deduplicated",
        "needs_review",
        "no_fix_available",
        "patch_rejected",
        "triaged_failed",
        "verification_failed",
        "pr_failed",
        "pr_opened",
        "verified_dry_run",
    ]
