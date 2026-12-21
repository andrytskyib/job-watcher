"""Scratch databases (tests, e2e workers, run-once) never reach the app's data (ADR 0011 §8)."""

from typing import Any

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import make_url

from app import db
from app.config import settings
from app.db import create_database, is_local, scratch_url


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


def test_fresh_create_drops_a_database_its_role_still_has_open() -> None:
    url = scratch_url("drop_unit")
    create_database(url)
    with psycopg.connect(
        url.set(drivername="postgresql").render_as_string(hide_password=False)
    ) as held:
        create_database(url, fresh=True)  # ends `held`, then drops without WITH (FORCE)
        assert _dead(held)


def _dead(c: psycopg.Connection[Any]) -> bool:
    try:
        c.execute("SELECT 1")
    except psycopg.OperationalError:
        return True
    return False


class _Busy:
    """Stands in for the maintenance connection: DROP keeps finding the database in use."""

    def __init__(self, busy_drops: int) -> None:
        self.busy_drops, self.drops = busy_drops, 0

    def execute(self, query: object, params: object = None) -> None:
        if isinstance(query, sql.Composed):
            self.drops += 1
            if self.drops <= self.busy_drops:
                raise psycopg.errors.ObjectInUse("in use")


@pytest.mark.parametrize("busy_drops", [1, 2])
def test_drop_retries_while_the_database_is_busy(
    busy_drops: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(db.time, "sleep", lambda _: None)
    c = _Busy(busy_drops)
    db._drop(c, "x", sql.Identifier("x"))  # type: ignore[arg-type]
    assert c.drops == busy_drops + 1


def test_drop_gives_up_after_three_busy_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db.time, "sleep", lambda _: None)
    with pytest.raises(psycopg.errors.ObjectInUse):
        db._drop(_Busy(3), "x", sql.Identifier("x"))  # type: ignore[arg-type]
