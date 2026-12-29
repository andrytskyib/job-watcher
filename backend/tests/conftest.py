import asyncio
import socket
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.auth import cookie_name, new_session
from app.db import create_database, get_db, make_engine, scratch_url
from app.main import app
from app.models import Base, Role, User, UserVacancyState, Vacancy
from app.services import passwords
from app.services.dedupe import dedupe_key
from app.services.rate_limit import limiter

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

    connect, pair = socket.socket.connect, socket.socketpair
    pairing = threading.local()

    def guard(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("Network access in tests is forbidden; use tests/fixtures/")

    def guarded_connect(*args: Any) -> None:
        return connect(*args) if getattr(pairing, "on", False) else guard()

    def socketpair(*args: Any, **kwargs: Any) -> tuple[socket.socket, socket.socket]:
        # Windows has no native socketpair: Python connects two loopback sockets instead, and
        # every asyncio event loop needs a pair. Only that connect is let through.
        pairing.on = True
        try:
            return pair(*args, **kwargs)
        finally:
            pairing.on = False

    monkeypatch.setattr(socket, "socketpair", socketpair)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    # The Windows event loop connects without socket.connect.
    monkeypatch.setattr(asyncio.BaseEventLoop, "create_connection", guard)
    monkeypatch.setattr(socket, "create_connection", guard)


@pytest.fixture(autouse=True)
def _fixed_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    """load_sources() reads a fixed list: a new source must not change unrelated tests. Tests of
    the real config/sources.yaml pass CONFIG_PATH."""
    from app.config import settings

    monkeypatch.setattr(settings, "sources_file", FIXTURES / "sources.yaml")


@pytest.fixture(autouse=True)
def _no_telegram(monkeypatch: pytest.MonkeyPatch) -> None:
    """A bot token in backend/.env must not reach tests; test_notifier sets its own."""
    from app.config import settings

    monkeypatch.setattr(settings, "telegram_bot_token", None)


@pytest.fixture(autouse=True)
def _fresh_list_cache() -> None:
    """Tests share one DB, rolled back after each: no cached decision may leak between them."""
    from app.services import decision_cache

    decision_cache.clear()


@pytest.fixture(autouse=True)
def _fast_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    """A cheap scrypt, and no attempts counted by an earlier test."""
    monkeypatch.setattr(passwords, "N", 16)
    limiter.reset()


@pytest.fixture(scope="session")
def _engine() -> Iterator[Engine]:
    """One test database per session (ADR 0011 §8), schema rebuilt so it matches the models."""
    url = scratch_url()
    try:
        create_database(url, fresh=True)  # not drop_all: it misses tables of other branches
    except psycopg.OperationalError as e:
        pytest.exit(f"no Postgres at {url.render_as_string()}: run `make db-up` ({e})", 1)
    engine = make_engine(url)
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


ORIGIN = {"Origin": "http://testserver"}  # what a browser sends with every write


@pytest.fixture
def make_user(db: Session) -> Callable[..., User]:
    def _make(email: str = "admin@x.io", role: Role = Role.admin, **kw) -> User:
        kw.setdefault("password_hash", "")
        user = User(email=email, role=role, **kw)
        db.add(user)
        db.commit()
        return user

    return _make


@pytest.fixture
def anon(db: Session) -> Iterator[TestClient]:
    """Not signed in."""
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app, headers=ORIGIN)
    app.dependency_overrides.clear()


@pytest.fixture
def sign_in(db: Session, anon: TestClient) -> Callable[[User], TestClient]:
    """A client of its own for each user."""

    def _sign_in(user: User) -> TestClient:
        token = new_session(db, user)
        db.commit()
        c = TestClient(app, headers=ORIGIN)
        # The domain the client files the app's own cookies under, so those replace this one.
        c.cookies.set(cookie_name(), token, domain="testserver.local")
        return c

    return _sign_in


@pytest.fixture
def user(make_user: Callable[..., User]) -> User:
    """Who `client` is: the first admin."""
    return make_user()


@pytest.fixture
def client(user: User, sign_in: Callable[[User], TestClient]) -> TestClient:
    return sign_in(user)


@pytest.fixture
def add(db: Session, request: pytest.FixtureRequest) -> Callable[..., Vacancy]:
    """Adds a vacancy; `status` and `notes` are those of `user`."""
    n = iter(range(10_000))

    def _add(title: str = "Python Dev", company: str = "Acme", **kw) -> Vacancy:
        kw.setdefault("source", "dou")
        state = {k: kw.pop(k) for k in ("status", "notes") if k in kw}
        kw.setdefault("external_id", str(next(n)))
        v = Vacancy(
            title=title,
            company=company,
            url="https://x",
            dedupe_key=dedupe_key(company, title),
            **kw,
        )
        db.add(v)
        db.flush()
        if state:
            user = request.getfixturevalue("user")
            db.add(UserVacancyState(user_id=user.id, vacancy_id=v.id, **state))
        db.commit()
        return v

    return _add
