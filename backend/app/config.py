from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# "testserver" = Starlette's TestClient.
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "[::1]", "testserver"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Postgres (ADR 0011): postgresql+psycopg://user:pass@host:5432/db. No default: a missing
    # URL fails at startup. TEST_DATABASE_URL: the test role, for tests/e2e/run-once only.
    database_url: str
    test_database_url: str | None = None
    # Origins allowed to write, next to the app's own (app/middleware.py); :4200 = ng serve.
    cors_origins: list[str] = ["http://localhost:4200"]
    # Host header allowlist (TrustedHostMiddleware): blocks DNS rebinding.
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "testserver"]
    # e2e = Playwright harness (app/e2e.py): per-worker DBs, /__test__ routes, fake sources.
    app_env: Literal["dev", "e2e", "prod"] = "dev"
    fake_now: datetime | None = None  # frozen clock for app.models.utcnow (e2e only)
    sources_file: Path | None = None  # None = config/sources.yaml
    frontend_dist: Path | None = None  # serve this Angular build at "/"
    # Telegram notifications (services/notifier.py): off unless both are set.
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: str | None = None
    # Salary conversion for the filter engine: 1 unit = N USD. Env: RATES='{"USD": 1, ...}'.
    rates: dict[str, Annotated[float, Field(gt=0, allow_inf_nan=False)]] = {
        "USD": 1.0,
        "EUR": 1.08,
        "GBP": 1.27,
        "PLN": 0.25,
        "UAH": 0.024,
    }

    @model_validator(mode="after")
    def _no_plain_http_off_loopback(self) -> Self:
        """Only prod cookies are Secure (ADR 0010 §3)."""
        if self.app_env != "prod" and (extra := set(self.allowed_hosts) - LOOPBACK_HOSTS):
            raise ValueError(f"ALLOWED_HOSTS {sorted(extra)} needs APP_ENV=prod (behind HTTPS)")
        return self


settings = Settings()
