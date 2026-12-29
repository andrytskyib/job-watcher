"""Test-only wiring for the Playwright suite (e2e/). Mounted by main.py only when APP_ENV=e2e.

- Per-worker Postgres DB `<test db>_e2e_w<N>` (TEST_DATABASE_URL's role; ADR 0011 §9), chosen
  by the `x-e2e-worker` header (missing = worker "0").
- /__test__/reset, /__test__/seed, /__test__/user, /__test__/clock, /__test__/fake-source.
- /__fake_sources__/<path>: static pages from e2e/fixtures/sources/ (config/sources.e2e.yaml).
  Runs fetch them as /__fake_sources__/w<worker>/<path> through a fetcher of their own worker,
  and the run lock is per worker: parallel workers never see each other's failures or runs.

The scheduler is OFF in e2e mode (main.py's lifespan skips it): tests trigger runs explicitly.
"""

import json
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from psycopg import sql
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Receive, Scope, Send

from app import models
from app.api.runs import get_fetcher
from app.auth import cookie_name, first_admin, new_session
from app.config import settings
from app.db import SessionLocal, create_database, get_db, make_engine, scratch_url
from app.fetchers import PoliteFetcher
from app.models import Base, Role, Source, User, UserVacancyState, Vacancy
from app.schemas import Email, NewPassword
from app.services import decision_cache, scheduler
from app.services.dedupe import dedupe_key
from app.services.passwords import hash_password
from app.services.rate_limit import limiter
from app.services.scheduler import RunInProgress
from app.sources_config import load_sources

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "e2e" / "fixtures"
DB_NAME = "e2e_w"  # + worker number, see db.scratch_url; unit tests use their own

_LOCAL_CLIENTS = {"127.0.0.1", "::1", "testclient"}  # testclient = Starlette TestClient
_WORKER_RE = re.compile(r"\d{1,2}")  # caps the number of worker databases
_NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_FAKE = "/__fake_sources__/"
_FAKE_PATH_RE = re.compile(r"w(\d{1,2})/(.+)")  # w<worker>/<path>, as _WorkerFetcher asks
_DATES = (
    "published_at",
    "expires_at",
    "first_seen_at",
    "last_seen_at",
    "last_run_at",
    "status_changed_at",
)
_STATE = ("status", "notes", "status_changed_at")  # per user, not columns of vacancies

_worker: ContextVar[str] = ContextVar("e2e_worker", default="0")
_engines: dict[str, Engine] = {}
_engines_lock = threading.Lock()
_clocks: dict[str, datetime] = {}
_failing: dict[tuple[str, str], int] = {}  # (worker, fake source path) -> HTTP status
_fetchers: dict[str, PoliteFetcher] = {}  # per worker, so response caches never cross workers
_running: set[str] = set()  # workers with a run going


def _naive_utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(tzinfo=None) if dt.tzinfo else dt


def _now() -> datetime | None:
    w = _worker.get()
    if w in _clocks:
        return _clocks[w]
    return _naive_utc(settings.fake_now) if settings.fake_now else None


class _WorkerFetcher:
    """The run's fetcher. A fake-source request carries no worker header, so the worker goes
    into its path; each worker has its own PoliteFetcher (cache, robots, delays)."""

    async def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        w = _worker.get()
        if w not in _fetchers:
            _fetchers[w] = PoliteFetcher.from_config(load_sources())
        return await _fetchers[w].get_text(url.replace(_FAKE, f"{_FAKE}w{w}/", 1), params)


async def _drop_fetcher(w: str) -> None:
    """Forget worker `w`'s fetcher: its response cache would keep serving a page whose fake
    status has changed since."""
    if (f := _fetchers.pop(w, None)) is not None:
        await f.aclose()


async def close_fetchers() -> None:
    """Shutdown: e2e runs never use the scheduler's shared fetcher, only these."""
    while _fetchers:
        await _fetchers.popitem()[1].aclose()


@contextmanager
def _exclusive_per_worker() -> Iterator[None]:
    """scheduler.exclusive, per worker: one worker's run never answers 409 to another."""
    w = _worker.get()
    if w in _running:
        raise RunInProgress
    _running.add(w)
    try:
        yield
    finally:
        _running.discard(w)


def _engine() -> Engine:
    """Worker w's database: created on first use, schema rebuilt then (ADR 0011 §9)."""
    w = _worker.get()
    # Sync endpoints run in a threadpool: a worker's first requests may arrive together.
    # ponytail: one global lock, only held on a worker's first use.
    with _engines_lock:
        if w not in _engines:
            url = scratch_url(f"{DB_NAME}{w}")
            create_database(url, fresh=True)
            engine = make_engine(url)
            Base.metadata.create_all(engine)
            _engines[w] = engine
        return _engines[w]


def _truncate(engine: Engine) -> None:
    tables = sql.SQL(", ").join(sql.Identifier(t.name) for t in Base.metadata.sorted_tables)
    with engine.begin() as c:  # psycopg runs it inside this transaction
        c.connection.driver_connection.execute(  # type: ignore[union-attr]
            sql.SQL("TRUNCATE {} RESTART IDENTITY CASCADE").format(tables)
        )


def _db() -> Iterator[Session]:
    with Session(_engine(), expire_on_commit=False) as db:
        yield db


class _WorkerMiddleware:
    """Pure ASGI (not BaseHTTPMiddleware) so the ContextVar reaches sync endpoints."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        # A custom header forces a CORS preflight, so other sites open in the developer's
        # browser can't fire these state-changing test routes with a simple POST.
        if scope["path"].startswith("/__test__/") and b"x-e2e-worker" not in headers:
            return await Response("x-e2e-worker header required", 403)(scope, receive, send)
        client = (scope.get("client") or ("",))[0]
        if scope["path"].startswith("/__test__/") and client not in _LOCAL_CLIENTS:
            return await Response("test routes are loopback-only", 403)(scope, receive, send)
        raw = headers.get(b"x-e2e-worker", b"0").decode("latin-1")
        if not _WORKER_RE.fullmatch(raw):
            return await Response("bad x-e2e-worker", 400)(scope, receive, send)
        token = _worker.set(raw)
        try:
            await self.app(scope, receive, send)
        finally:
            _worker.reset(token)


class SeedIn(BaseModel):
    file: str | None = None
    vacancies: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    # Whose status/notes the vacancies carry (email); default: the first admin, if any.
    user: Email | None = None


class UserIn(BaseModel):
    email: Email
    role: Role = Role.user
    password: NewPassword | None = None  # None = can't sign in with one; skips the slow hash


class ClockIn(BaseModel):
    now: datetime | None = None  # None = back to FAKE_NOW / real time


class FakeSourceIn(BaseModel):
    path: str
    status: int = Field(500, ge=200, le=599)  # 200 = serve normally again


def _rows(data: dict[str, Any]) -> list[tuple[Base, dict[str, Any]]]:
    """Each row, and for a vacancy the per-user state given with it."""
    out: list[tuple[Base, dict[str, Any]]] = []
    for s in data.get("sources", []):
        out.append((Source(**_dates(s)), {}))
    for i, v in enumerate(data.get("vacancies", [])):
        v = _dates(v)
        v.setdefault("source", "dou")
        v.setdefault("external_id", f"e2e-{i}")
        v.setdefault("url", f"https://example.com/jobs/{v['source']}/{v['external_id']}")
        v.setdefault("dedupe_key", dedupe_key(v.get("company", ""), v["title"]))
        state = {k: v.pop(k) for k in _STATE if k in v}
        out.append((Vacancy(**v), state))
    return out


def _dates(row: dict[str, Any]) -> dict[str, Any]:
    row = dict(row)
    for k in _DATES:
        if isinstance(row.get(k), str):
            row[k] = _naive_utc(datetime.fromisoformat(row[k]))
    return row


def _inside(base: Path, rel: str) -> Path:
    p = (base / rel).resolve()
    if not p.is_relative_to(base.resolve()) or not p.is_file():
        raise HTTPException(404)
    return p


def mount_e2e(app: FastAPI) -> None:
    # Fails at startup if misconfigured. Code that opens SessionLocal itself (scheduler, seed)
    # gets a scratch DB too, never DATABASE_URL's (ADR 0011 §8); the engine connects lazily.
    SessionLocal.configure(bind=make_engine(scratch_url(f"{DB_NAME}0")))
    app.add_middleware(_WorkerMiddleware)
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_fetcher] = _WorkerFetcher
    setattr(scheduler, "exclusive", _exclusive_per_worker)  # noqa: B010 (module function)
    models.fake_now = _now

    @app.post("/__test__/reset", status_code=204)
    async def reset() -> None:
        w = _worker.get()
        await _drop_fetcher(w)
        _truncate(_engine())
        _clocks.pop(w, None)
        # Same DB, same ids, frozen clock: cached decisions would describe old rows.
        decision_cache.clear()
        limiter.reset()  # process-wide, and every worker is the same IP
        # A crashed test can't poison this worker's later ones.
        for key in [k for k in _failing if k[0] == w]:
            del _failing[key]

    @app.post("/__test__/seed")
    def seed(body: SeedIn) -> dict[str, int]:
        data = body.model_dump()
        if body.file is not None:
            if not _NAME_RE.fullmatch(body.file):
                raise HTTPException(422, "invalid seed file name")
            path = _inside(FIXTURES / "seed", f"{body.file}.json")
            data = json.loads(path.read_text(encoding="utf-8"))
        rows = _rows(data)
        with Session(_engine()) as db:
            if body.user is None:
                owner = first_admin(db)
            elif (owner := db.scalar(select(User).where(User.email == body.user))) is None:
                raise HTTPException(422, "no such user")
            db.add_all([r for r, _ in rows])
            db.flush()
            for r, state in rows:
                if owner and state and isinstance(r, Vacancy):
                    db.add(UserVacancyState(user_id=owner.id, vacancy_id=r.id, **state))
            db.commit()
        return {"rows": len(rows)}

    @app.post("/__test__/user")
    def user(body: UserIn) -> dict[str, Any]:
        """Creates a user already signed in: the session cookie for Playwright's contexts."""
        with Session(_engine(), expire_on_commit=False) as db:
            u = User(
                email=body.email,
                role=body.role,
                password_hash=hash_password(body.password) if body.password else "",
            )
            db.add(u)
            db.flush()
            token = new_session(db, u)
            db.commit()
            return {"id": u.id, "cookie": {"name": cookie_name(), "value": token}}

    @app.post("/__test__/clock")
    def clock(body: ClockIn) -> dict[str, str | None]:
        if body.now is None:
            _clocks.pop(_worker.get(), None)
        else:
            _clocks[_worker.get()] = _naive_utc(body.now)
        now = _now()
        return {"now": now.isoformat() if now else None}

    @app.post("/__test__/fake-source", status_code=204)
    async def fake_source(body: FakeSourceIn) -> None:
        key = (_worker.get(), body.path.strip("/"))
        await _drop_fetcher(key[0])  # else a cached copy would hide the new status
        if body.status == 200:
            _failing.pop(key, None)
        else:
            _failing[key] = body.status

    @app.get("/__fake_sources__/{path:path}")
    def fake_sources(path: str) -> Response:
        m = _FAKE_PATH_RE.fullmatch(path)
        key = (m[1], m[2]) if m else (_worker.get(), path)  # a plain path: the header's worker
        path = key[1]
        if key in _failing:
            return Response("fake failure", _failing[key])
        return FileResponse(_inside(FIXTURES / "sources", path))
