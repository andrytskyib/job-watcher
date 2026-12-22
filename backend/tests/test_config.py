from collections.abc import Callable

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.sources_config import Defaults, SourceConfig


@pytest.mark.parametrize("rate", [0, -1, float("inf"), float("nan")])
def test_rates_must_be_positive_and_finite(rate: float) -> None:
    with pytest.raises(ValidationError):
        Settings(rates={"USD": rate})


@pytest.mark.parametrize(
    "bad",
    [
        lambda: Defaults(user_agent="x", interval_minutes=0),
        lambda: Defaults(user_agent="x", jitter_minutes=-1),
        lambda: SourceConfig(name="a", scraper="DouScraper", base_url="u", interval_minutes=-5),
    ],
)
def test_schedule_minutes_are_bounded(bad: Callable[[], object]) -> None:
    with pytest.raises(ValidationError):
        bad()


def test_a_public_host_needs_prod() -> None:
    """Only prod cookies are Secure (ADR 0010 §3)."""
    with pytest.raises(ValidationError, match=r"jobs\.example.*needs APP_ENV=prod"):
        Settings(app_env="dev", allowed_hosts=["localhost", "jobs.example"])
    prod = Settings(app_env="prod", allowed_hosts=["jobs.example"], cors_origins=[])
    assert prod.app_env == "prod"
    assert Settings(app_env="dev", allowed_hosts=["localhost", "[::1]"]).app_env == "dev"


@pytest.mark.parametrize(
    "bad",
    [
        {"allowed_hosts": []},
        {"allowed_hosts": ["*"]},
        {"allowed_hosts": ["*.example"]},
        {"cors_origins": ["http://localhost:4200"]},
        {"cors_origins": ["*"]},
    ],
)
def test_prod_refuses_an_open_config(bad: dict[str, list[str]]) -> None:
    """ADR 0010 §8."""
    good = {"allowed_hosts": ["jobs.example"], "cors_origins": ["https://jobs.example"]}
    Settings(app_env="prod", **good)
    with pytest.raises(ValidationError, match="APP_ENV=prod"):
        Settings(app_env="prod", **good | bad)
