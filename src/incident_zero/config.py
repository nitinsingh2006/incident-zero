from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    mock_mode: bool = False

    github_token: str = ""
    github_repo: str = ""
    github_base_branch: str = "main"

    cooldown_seconds: int = 60
    use_docker_sandbox: bool = False
    sandbox_docker_image: str = "incident-zero-sandbox:latest"
    sandbox_timeout_seconds: int = 30

    ingest_api_key: str = ""
    enable_demo_endpoints: bool = True
    sqlite_db_path: str = "incident_zero.db"

    project_root: Path = Path(__file__).resolve().parents[2]
    target_service_dir: str = "demo_service"
    target_file_rel: str = "demo_service/app.py"
    target_test_rel: str = "demo_service/tests/test_app.py"
    target_app_import: str = "demo_service.app:app"

    @property
    def effective_mock_mode(self) -> bool:
        return self.mock_mode or not bool(self.gemini_api_key.strip())


settings = Settings()
