from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./jobwatcher.db"
    cors_origins: list[str] = ["http://localhost:4200"]
    # e2e = Playwright harness (app/e2e.py): per-worker DBs, /__test__ routes, fake sources.
    app_env: Literal["dev", "e2e", "prod"] = "dev"
    fake_now: datetime | None = None  # frozen clock for app.models.utcnow (e2e only)
    sources_file: Path | None = None  # None = config/sources.yaml
    frontend_dist: Path | None = None  # serve this Angular build at "/" (e2e only)


settings = Settings()
