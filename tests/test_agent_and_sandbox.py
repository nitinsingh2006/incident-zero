from pathlib import Path

from incident_zero.agent import RootCauseAgent
from incident_zero.config import settings
from incident_zero.models import LogEvent, PatchProposal, RCAReport
from incident_zero.sandbox import SandboxVerifier


def test_agent_and_sandbox_fix_zero_division():
    source_path = Path(settings.project_root) / settings.target_file_rel
    source_code = source_path.read_text(encoding="utf-8")

    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=500,
        latency_ms=410.0,
        error_type="ZeroDivisionError",
        traceback="ZeroDivisionError: float division by zero on split_between",
        request_payload={"item_id": "laptop", "quantity": 1, "split_between": 0},
    )

    agent = RootCauseAgent(mock_mode=True)
    proposal = agent.propose_patch(event, settings.target_file_rel, source_code)
    assert proposal.mode == "mock"
    assert "split_between <= 0" in proposal.updated_content

    verifier = SandboxVerifier(use_docker=False)
    result = verifier.verify(event, proposal)
    assert result.passed is True
    assert result.pytest_passed is True
    assert result.replay_passed is True
    assert result.replay_status_code == 400


def test_sandbox_rejects_broken_patch():
    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=500,
        latency_ms=200.0,
        request_payload={"item_id": "laptop", "quantity": 1, "split_between": 0},
    )
    broken = PatchProposal(
        file_path=settings.target_file_rel,
        updated_content="this is not valid python syntax !!!",
        rca=RCAReport(
            root_cause="test",
            severity="low",
            affected_file=settings.target_file_rel,
            fix_summary="broken",
            confidence=0.1,
        ),
        mode="mock",
    )
    verifier = SandboxVerifier(use_docker=False)
    result = verifier.verify(event, broken)
    assert result.passed is False
    assert result.pytest_passed is False
