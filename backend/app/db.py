import os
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


def scratch_url(name: str = "") -> URL:
    """A database of the test role (TEST_DATABASE_URL): `<db>`, or `<db>_<name>`. Never the
    app's database (ADR 0011 §8). Every name in use, all created on demand and kept:
    - (none): the pytest session (tests/conftest.py)
    - e2e_w<N>: Playwright worker N (app/e2e.py); e2e_unit_w<N>: its unit tests
    - runonce: `make run-once` (app/cli.py); runonce_unit: its unit tests
    - migrations: tests/test_migrations.py
    - gate_schema, gate_smoke: scripts/gates/schema.sh, smoke.sh"""
    if not settings.test_database_url:
        raise RuntimeError("TEST_DATABASE_URL is not set (see backend/.env.example)")
    base = make_url(settings.test_database_url)
    if not is_local(base):
        raise RuntimeError(
            "TEST_DATABASE_URL must point at Postgres on this machine: host 127.0.0.1, "
            "localhost or ::1, and no host/hostaddr/service override (URL or PG* env)"
        )
    url = base.set(database=f"{base.database}_{name}" if name else base.database)
    if url.database == make_url(settings.database_url).database:
        raise RuntimeError(f"refusing to use the app database {url.database!r} as scratch")
    return url


_LOOPBACK = {"127.0.0.1", "localhost", "::1"}  # localhost: trusted to resolve to loopback
_OVERRIDES = {"host", "hostaddr", "service"}  # libpq params that would redirect the connection


def is_local(url: URL) -> bool:
    """libpq opens its own sockets, past the tests' Python socket guard: scratch databases
    must be on loopback (ADR 0011 §8). Fails closed, Unix sockets included."""
    if _OVERRIDES & url.query.keys() or {"PGHOSTADDR", "PGSERVICE"} & os.environ.keys():
        return False
    return url.host in _LOOPBACK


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
