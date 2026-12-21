"""Scratch databases (tests, e2e workers, run-once) never reach the app's data (ADR 0011 §8)."""

import pytest
from sqlalchemy import make_url

from app.config import settings
from app.db import is_local, scratch_url


def test_scratch_url_appends_the_name_to_the_test_database() -> None:
    assert settings.test_database_url
    base = make_url(settings.test_database_url)
    assert scratch_url("runonce").database == f"{base.database}_runonce"


def test_scratch_url_refuses_the_app_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "test_database_url", settings.database_url)
    with pytest.raises(RuntimeError, match="refusing to use the app database"):
        scratch_url()


def test_scratch_url_needs_test_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "test_database_url", None)
    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL is not set"):
        scratch_url()


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://u:p@127.0.0.1:5432/t",
        "postgresql+psycopg://u:p@localhost/t",
        "postgresql+psycopg://u:p@[::1]:5432/t",
        "postgresql+psycopg://u:p@127.0.0.1/t?sslmode=disable",
    ],
)
def test_local_test_databases_are_accepted(url: str) -> None:
    assert is_local(make_url(url))


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://u:p@db.example.com/t",
        "postgresql+psycopg://u:p@10.0.0.5/t",
        "postgresql+psycopg://u:p@/t?host=/tmp",  # Unix socket: refused, fails closed
        "postgresql+psycopg://u:p@127.0.0.1/t?host=db.example.com",
        "postgresql+psycopg://u:p@127.0.0.1/t?hostaddr=10.0.0.5",
        "postgresql+psycopg://u:p@127.0.0.1/t?service=remote",
    ],
)
def test_remote_or_redirected_test_databases_are_refused(url: str) -> None:
    assert not is_local(make_url(url))


@pytest.mark.parametrize("var", ["PGHOSTADDR", "PGSERVICE"])
def test_libpq_env_redirects_are_refused(var: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(var, "x")
    with pytest.raises(RuntimeError, match="must point at Postgres on this machine"):
        scratch_url()
