import subprocess
from pathlib import Path
from unittest.mock import MagicMock

from incident_zero.config import settings
from incident_zero.models import LogEvent, PatchProposal, RCAReport
from incident_zero.sandbox import SandboxVerifier


def _make_proposal(mode: str = "gemini") -> PatchProposal:
    source = (Path(settings.project_root) / settings.target_file_rel).read_text(encoding="utf-8")
    return PatchProposal(
        file_path=settings.target_file_rel,
        updated_content=source,
        rca=RCAReport(
            root_cause="test",
            severity="high",
            affected_file=settings.target_file_rel,
            fix_summary="test",
            confidence=0.9,
        ),
        mode=mode,  # type: ignore[arg-type]
    )


def test_llm_patch_refused_without_docker(monkeypatch):
    called = False

    def fake_run(*args, **kwargs):
        nonlocal called
        called = True
        return MagicMock(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    event = LogEvent(endpoint="/checkout", method="POST", status_code=500, latency_ms=100.0)
    verifier = SandboxVerifier(use_docker=False)
    res = verifier.verify(event, _make_proposal("gemini"))

    assert res.passed is False
    assert "Docker" in (res.error_message or "")
    assert called is False


def test_docker_sandbox_runs_both_pytest_and_replay_with_network_none(monkeypatch):
    commands: list[list[str]] = []

    def fake_which(name: str) -> str | None:
        return "/usr/bin/docker" if name == "docker" else None

    def fake_run(cmd, *args, **kwargs):
        commands.append(cmd)
        if any("pytest" in part for part in cmd):
            return MagicMock(returncode=0, stdout="3 passed", stderr="")
        return MagicMock(returncode=0, stdout="400\n", stderr="")

    monkeypatch.setattr("shutil.which", fake_which)
    monkeypatch.setattr(subprocess, "run", fake_run)

    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=500,
        latency_ms=100.0,
        request_payload={"item_id": "laptop", "quantity": 1, "split_between": 0},
    )
    verifier = SandboxVerifier(use_docker=True)
    res = verifier.verify(event, _make_proposal("gemini"))

    assert res.passed is True
    assert res.sandbox_mode == "docker"
    assert res.replay_status_code == 400
    assert len(commands) == 2
    for cmd in commands:
        assert cmd[0] == "docker"
        assert "--network" in cmd and "none" in cmd
        assert settings.sandbox_docker_image in cmd


def test_mock_subprocess_uses_clean_env_without_secrets(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret-gemini")
    monkeypatch.setenv("GITHUB_TOKEN", "super-secret-github")
    captured_envs: list[dict[str, str]] = []

    orig_run = subprocess.run

    def spy_run(cmd, *args, **kwargs):
        assert kwargs.get("env") is not None
        captured_envs.append(dict(kwargs["env"]))
        return orig_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy_run)

    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=500,
        latency_ms=100.0,
        request_payload={"item_id": "laptop", "quantity": 1, "split_between": 1},
    )
    verifier = SandboxVerifier(use_docker=False)
    verifier.verify(event, _make_proposal("mock"))

    assert len(captured_envs) >= 1
    for env in captured_envs:
        assert "GEMINI_API_KEY" not in env
        assert "GITHUB_TOKEN" not in env
