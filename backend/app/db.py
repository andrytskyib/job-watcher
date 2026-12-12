import sqlite3
from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import Depends
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings


def make_engine(url: str, **kw: Any) -> Engine:
    if not url.startswith("sqlite"):
        return create_engine(url, **kw)
    engine = create_engine(url, connect_args={"check_same_thread": False}, **kw)

    @event.listens_for(engine, "connect")
    def _sqlite_setup(conn: sqlite3.Connection, _: object) -> None:
        # SQLite's built-in lower() is ASCII-only; override so ILIKE works for Cyrillic.
        conn.create_function("lower", 1, lambda s: s.lower() if isinstance(s, str) else s)
        conn.execute("PRAGMA foreign_keys=ON")

    return engine


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db


DB = Annotated[Session, Depends(get_db)]
