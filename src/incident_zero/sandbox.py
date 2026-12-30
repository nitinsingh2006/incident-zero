import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from incident_zero.config import settings
from incident_zero.models import LogEvent, PatchProposal, VerificationResult


class SandboxVerifier:
    """Verifies a proposed patch inside an isolated Docker container or clean-env mock subprocess."""

    def __init__(
        self,
        project_root: Path | None = None,
        use_docker: bool | None = None,
        target_service_dir: str | None = None,
        target_test_rel: str | None = None,
        target_app_import: str | None = None,
    ) -> None:
        self.project_root = project_root or settings.project_root
        self.use_docker = use_docker if use_docker is not None else settings.use_docker_sandbox
        self.target_service_dir = target_service_dir or settings.target_service_dir
        self.target_test_rel = target_test_rel or settings.target_test_rel
        self.target_app_import = target_app_import or settings.target_app_import

    def verify(self, event: LogEvent, proposal: PatchProposal) -> VerificationResult:
        docker_available = bool(shutil.which("docker"))

        # Never execute LLM-generated code on the host without Docker.
        if proposal.mode == "gemini" and (not self.use_docker or not docker_available):
            return VerificationResult(
                passed=False,
                sandbox_mode="docker",
                pytest_passed=False,
                pytest_output="",
                replay_status_code=None,
                replay_passed=False,
                error_message="Refused to execute LLM-generated code without Docker sandbox.",
            )

        with tempfile.TemporaryDirectory(prefix="incident_zero_sandbox_") as tmp_dir:
            sandbox_root = Path(tmp_dir)
            os.chmod(sandbox_root, 0o755)
            src_service = self.project_root / self.target_service_dir
            dst_service = sandbox_root / self.target_service_dir
            shutil.copytree(src_service, dst_service)

            target_file = sandbox_root / proposal.file_path
            target_file.parent.mkdir(parents=True, exist_ok=True)
            target_file.write_text(proposal.updated_content, encoding="utf-8")

            if self.use_docker and docker_available:
                return self._run_in_docker(sandbox_root, event)

            return self._run_in_subprocess(sandbox_root, event)

    @staticmethod
    def _clean_env(sandbox_root: Path) -> dict[str, str]:
        return {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "PYTHONPATH": str(sandbox_root),
        }

    def _build_replay_script(self, event: LogEvent) -> str:
        payload_json = json.dumps(event.request_payload or {})
        module_name, attr_name = self.target_app_import.split(":", 1)
        return (
            "import json\n"
            "from fastapi.testclient import TestClient\n"
            f"from {module_name} import {attr_name} as app\n"
            "client = TestClient(app, raise_server_exceptions=False)\n"
            f"payload = json.loads({payload_json!r})\n"
            f"res = client.request({event.method!r}, {event.endpoint!r}, json=payload if {event.method!r} != 'GET' else None)\n"
            "print(res.status_code)\n"
        )

    @staticmethod
    def _parse_replay_result(proc: subprocess.CompletedProcess[str]) -> tuple[int | None, bool, str | None]:
        if proc.returncode != 0:
            return None, False, (proc.stderr or proc.stdout).strip()
        try:
            lines = [line for line in proc.stdout.strip().splitlines() if line.strip()]
            status_code = int(lines[-1])
            return status_code, status_code < 500, None
        except (IndexError, ValueError):
            return None, False, f"Unexpected replay output: {proc.stdout}"

    def _run_in_subprocess(self, sandbox_root: Path, event: LogEvent) -> VerificationResult:
        clean_env = self._clean_env(sandbox_root)
        timeout = settings.sandbox_timeout_seconds
        try:
            pytest_proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", self.target_test_rel],
                cwd=sandbox_root,
                env=clean_env,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            pytest_passed = pytest_proc.returncode == 0
            pytest_output = (pytest_proc.stdout + "\n" + pytest_proc.stderr).strip()

            replay_proc = subprocess.run(
                [sys.executable, "-c", self._build_replay_script(event)],
                cwd=sandbox_root,
                env=clean_env,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            replay_status, replay_passed, replay_err = self._parse_replay_result(replay_proc)
        except subprocess.TimeoutExpired:
            return VerificationResult(
                passed=False,
                sandbox_mode="subprocess",
                pytest_passed=False,
                pytest_output="",
                replay_status_code=None,
                replay_passed=False,
                error_message="Sandbox execution timed out.",
            )

        return VerificationResult(
            passed=pytest_passed and replay_passed,
            sandbox_mode="subprocess",
            pytest_passed=pytest_passed,
            pytest_output=pytest_output,
            replay_status_code=replay_status,
            replay_passed=replay_passed,
            error_message=replay_err,
        )

    def _docker_base_cmd(self, sandbox_root: Path) -> list[str]:
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--cap-drop",
            "ALL",
            "--memory",
            "512m",
            "--cpus",
            "1",
        ]
        if hasattr(os, "getuid"):
            cmd.extend(["--user", f"{os.getuid()}:{os.getgid()}"])
        cmd.extend(
            [
                "-v",
                f"{sandbox_root}:/workspace",
                "-w",
                "/workspace",
                "-e",
                "PYTHONPATH=/workspace",
                "-e",
                "PYTHONDONTWRITEBYTECODE=1",
                settings.sandbox_docker_image,
            ]
        )
        return cmd

    def _run_in_docker(self, sandbox_root: Path, event: LogEvent) -> VerificationResult:
        base_cmd = self._docker_base_cmd(sandbox_root)
        timeout = settings.sandbox_timeout_seconds
        try:
            pytest_proc = subprocess.run(
                base_cmd + ["python", "-m", "pytest", "-q", "-o", "cache_dir=/tmp/pytest_cache", self.target_test_rel],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            pytest_passed = pytest_proc.returncode == 0
            pytest_output = (pytest_proc.stdout + "\n" + pytest_proc.stderr).strip()

            replay_proc = subprocess.run(
                base_cmd + ["python", "-c", self._build_replay_script(event)],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            replay_status, replay_passed, replay_err = self._parse_replay_result(replay_proc)
        except subprocess.TimeoutExpired:
            return VerificationResult(
                passed=False,
                sandbox_mode="docker",
                pytest_passed=False,
                pytest_output="",
                replay_status_code=None,
                replay_passed=False,
                error_message="Docker sandbox execution timed out.",
            )

        return VerificationResult(
            passed=pytest_passed and replay_passed,
            sandbox_mode="docker",
            pytest_passed=pytest_passed,
            pytest_output=pytest_output,
            replay_status_code=replay_status,
            replay_passed=replay_passed,
            error_message=replay_err,
        )
