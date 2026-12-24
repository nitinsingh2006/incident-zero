import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from incident_zero.config import settings
from incident_zero.models import LogEvent, PatchProposal, VerificationResult


class SandboxVerifier:
    """Verifies a proposed patch inside an isolated temporary workspace or Docker container."""

    def __init__(self, project_root: Path | None = None, use_docker: bool | None = None) -> None:
        self.project_root = project_root or settings.project_root
        self.use_docker = use_docker if use_docker is not None else settings.use_docker_sandbox

    def verify(self, event: LogEvent, proposal: PatchProposal) -> VerificationResult:
        with tempfile.TemporaryDirectory(prefix="incident_zero_sandbox_") as tmp_dir:
            sandbox_root = Path(tmp_dir)
            src_service = self.project_root / settings.target_service_dir
            dst_service = sandbox_root / settings.target_service_dir
            shutil.copytree(src_service, dst_service)

            target_file = sandbox_root / proposal.file_path
            target_file.parent.mkdir(parents=True, exist_ok=True)
            target_file.write_text(proposal.updated_content, encoding="utf-8")

            if self.use_docker and shutil.which("docker"):
                return self._run_in_docker(sandbox_root, event)

            return self._run_in_subprocess(sandbox_root, event)

    def _run_in_subprocess(self, sandbox_root: Path, event: LogEvent) -> VerificationResult:
        env_python = sys.executable
        pytest_proc = subprocess.run(
            [env_python, "-m", "pytest", "-q", settings.target_test_rel],
            cwd=sandbox_root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        pytest_passed = pytest_proc.returncode == 0
        pytest_output = (pytest_proc.stdout + "\n" + pytest_proc.stderr).strip()

        replay_status, replay_passed, replay_err = self._replay_request(sandbox_root, event)

        return VerificationResult(
            passed=pytest_passed and replay_passed,
            sandbox_mode="subprocess",
            pytest_passed=pytest_passed,
            pytest_output=pytest_output,
            replay_status_code=replay_status,
            replay_passed=replay_passed,
            error_message=replay_err,
        )

    def _run_in_docker(self, sandbox_root: Path, event: LogEvent) -> VerificationResult:
        cmd = [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{sandbox_root}:/workspace",
            "-w",
            "/workspace",
            "python:3.12-slim",
            "sh",
            "-c",
            f"pip install -q fastapi httpx pytest && python -m pytest -q {settings.target_test_rel}",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        pytest_passed = proc.returncode == 0
        pytest_output = (proc.stdout + "\n" + proc.stderr).strip()
        replay_status, replay_passed, replay_err = self._replay_request(sandbox_root, event)

        return VerificationResult(
            passed=pytest_passed and replay_passed,
            sandbox_mode="docker",
            pytest_passed=pytest_passed,
            pytest_output=pytest_output,
            replay_status_code=replay_status,
            replay_passed=replay_passed,
            error_message=replay_err,
        )

    @staticmethod
    def _replay_request(sandbox_root: Path, event: LogEvent) -> tuple[int | None, bool, str | None]:
        payload_json = json.dumps(event.request_payload or {})
        script = (
            "import json\n"
            "from fastapi.testclient import TestClient\n"
            "from demo_service.app import app\n"
            "client = TestClient(app, raise_server_exceptions=False)\n"
            f"payload = json.loads({payload_json!r})\n"
            f"res = client.request({event.method!r}, {event.endpoint!r}, json=payload if {event.method!r} != 'GET' else None)\n"
            "print(res.status_code)\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=sandbox_root,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            return None, False, (proc.stderr or proc.stdout).strip()

        try:
            status_code = int(proc.stdout.strip().splitlines()[-1])
            return status_code, status_code < 500, None
        except ValueError:
            return None, False, f"Unexpected replay output: {proc.stdout}"
