from pathlib import Path

from incident_zero.config import settings


def test_dockerfile_does_not_force_mock_mode():
    dockerfile = (Path(settings.project_root) / "Dockerfile").read_text(encoding="utf-8")
    assert "MOCK_MODE" not in dockerfile


def test_docker_compose_works_without_env_file():
    compose = (Path(settings.project_root) / "docker-compose.yml").read_text(encoding="utf-8")
    assert "env_file:" not in compose
