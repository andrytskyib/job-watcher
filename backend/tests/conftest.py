from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db, make_engine
from app.main import app
from app.models import Base, SourceKind, Vacancy
from app.services.dedupe import dedupe_key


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
        kw.setdefault("source", SourceKind.dou)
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
