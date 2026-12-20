import socket
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db, make_engine
from app.main import app
from app.models import Base, Vacancy
from app.services.dedupe import dedupe_key

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never hit the network: use fixtures (CLAUDE.md rule)."""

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
    """Each test DB reuses ids: no decision may leak between tests."""
    from app.services import decision_cache

    decision_cache.clear()


@pytest.fixture
def db() -> Iterator[Session]:
    engine = make_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(engine, expire_on_commit=False)() as s:
        yield s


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
