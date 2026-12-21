import socket
from collections.abc import Callable, Iterator
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.db import create_database, get_db, make_engine, scratch_url
from app.main import app
from app.models import Base, Vacancy
from app.services.dedupe import dedupe_key

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True, scope="session")
def _local_test_db() -> None:
    """Stop the whole session, before any test, if TEST_DATABASE_URL is missing, remote or the
    app's database (app.db.scratch_url checks it; ADR 0011 §8)."""
    try:
        scratch_url()
    except RuntimeError as e:
        pytest.exit(str(e), 1)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never hit the network: use fixtures (CLAUDE.md rule). Postgres is reached through
    libpq's own sockets, so the test database (TEST_DATABASE_URL) stays reachable."""

    def guard(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Network access in tests is forbidden; use tests/fixtures/")

    monkeypatch.setattr(socket.socket, "connect", guard)
    monkeypatch.setattr(socket, "create_connection", guard)


@pytest.fixture(autouse=True)
def _no_telegram(monkeypatch: pytest.MonkeyPatch) -> None:
    """A bot token in backend/.env must not reach tests; test_notifier sets its own."""
    from app.config import settings

    monkeypatch.setattr(settings, "telegram_bot_token", None)
    monkeypatch.setattr(settings, "telegram_chat_id", None)


@pytest.fixture(autouse=True)
def _fresh_list_cache() -> None:
    """Tests share one DB, rolled back after each: no cached decision may leak between them."""
    from app.services import decision_cache

    decision_cache.clear()


@pytest.fixture(scope="session")
def _engine() -> Iterator[Engine]:
    """One test database per session (ADR 0011 §8), schema rebuilt so it matches the models."""
    url = scratch_url()
    try:
        create_database(url)
    except psycopg.OperationalError as e:
        pytest.exit(f"no Postgres at {url.render_as_string()}: run `make db-up` ({e})", 1)
    engine = make_engine(url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(_engine: Engine) -> Iterator[Session]:
    """Each test in one transaction, rolled back at the end; code under test may commit
    (a savepoint)."""
    with _engine.connect() as conn:
        outer = conn.begin()
        with Session(conn, join_transaction_mode="create_savepoint", expire_on_commit=False) as s:
            yield s
        outer.rollback()


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def add(db: Session) -> Callable[..., Vacancy]:
    n = iter(range(10_000))

    def _add(title: str = "Python Dev", company: str = "Acme", **kw) -> Vacancy:
        kw.setdefault("source", "dou")
        kw.setdefault("external_id", str(next(n)))
        v = Vacancy(
            title=title,
            company=company,
            url="https://x",
            dedupe_key=dedupe_key(company, title),
            **kw,
        )
        db.add(v)
        db.commit()
        return v

    return _add
