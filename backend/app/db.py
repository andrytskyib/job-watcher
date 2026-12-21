from collections.abc import Iterator
from typing import Annotated, Any

import psycopg
from fastapi import Depends
from psycopg import sql
from sqlalchemy import URL, create_engine, make_url
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

_UTC = "-c timezone=UTC"  # server-side now() agrees with the app clock (ADR 0011 §2)


def make_engine(url: str | URL, **kw: Any) -> Engine:
    return create_engine(url, connect_args={"options": _UTC}, **kw)


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db


DB = Annotated[Session, Depends(get_db)]


def scratch_url(suffix: str = "") -> URL:
    """A database of the test role (TEST_DATABASE_URL) for unit tests, e2e workers and
    run-once: `<db><suffix>`. Never the app's database (ADR 0011 §8)."""
    if not settings.test_database_url:
        raise RuntimeError("TEST_DATABASE_URL is not set (see backend/.env.example)")
    base = make_url(settings.test_database_url)
    url = base.set(database=f"{base.database}{suffix}")
    if url.database == make_url(settings.database_url).database:
        raise RuntimeError(f"refusing to use the app database {url.database!r} as scratch")
    return url


def create_database(url: URL, *, fresh: bool = False) -> None:
    """Create url's database if it's missing (fresh: drop it first), with the builtin C.UTF-8
    locale (ADR 0011 §4). Connects to the `postgres` maintenance database as url's role."""
    admin = url.set(drivername="postgresql", database="postgres")
    name = sql.Identifier(str(url.database))
    with psycopg.connect(admin.render_as_string(hide_password=False), autocommit=True) as c:
        if fresh:
            c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        exists = c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (url.database,))
        if exists.fetchone() is None:
            c.execute(
                sql.SQL(
                    "CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8' "
                    "LOCALE_PROVIDER builtin LOCALE 'C.UTF-8'"
                ).format(name)
            )
