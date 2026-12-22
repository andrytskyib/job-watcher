import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.exc import DataError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import auth, invites, profiles, runs, users, vacancies
from app.config import settings
from app.middleware import OriginMiddleware, SecurityHeadersMiddleware, redact_invites
from app.services import scheduler

log = logging.getLogger(__name__)


def mount_spa(app: FastAPI, dist: Path) -> None:
    """Serve the Angular build at "/": real files as is, a missing file 404, any other path
    (a client-side route) gets index.html."""
    dist = dist.resolve()
    if not (dist / "index.html").is_file():
        raise RuntimeError(f"FRONTEND_DIST has no index.html: {dist}")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith(("api/", "__")) or path == "api" or "\x00" in path:
            raise HTTPException(404)  # NUL: resolve() would raise
        path = "" if path == "index.html" else path  # served below, with no-cache
        f = (dist / path).resolve()
        if path and f.is_relative_to(dist) and f.is_file():
            return FileResponse(f)
        if "." in Path(path).name:  # a missing file, e.g. an old hashed bundle: not the app
            raise HTTPException(404)
        # Revalidated on every load, so a rebuild never leaves it pointing at deleted bundles.
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if settings.app_env == "e2e":  # e2e tests trigger runs explicitly
        try:
            yield
        finally:
            from app.e2e import close_fetchers

            await close_fetchers()
        return
    task = asyncio.create_task(scheduler.start())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await scheduler.close_shared_fetcher()


async def _invalid(_: Request, exc: Exception) -> JSONResponse:
    """FastAPI's default 422 echoes the rejected input, passwords included."""
    assert isinstance(exc, RequestValidationError)
    keep = ("type", "loc", "msg")
    return JSONResponse({"detail": [{k: e[k] for k in keep} for e in exc.errors()]}, 422)


async def _unstorable(request: Request, exc: Exception) -> JSONResponse:
    """Text that Postgres can't hold (a NUL) in any field: the client's mistake, not a 500."""
    assert isinstance(exc, DataError)
    # An error, as it may also be a bug in our own query. Not the text: it is private.
    where, why = f"{request.method} {request.url.path!r}", type(exc.orig).__name__
    log.error("database refused a value in %s: %s", where, why)
    return JSONResponse({"detail": "A value can't be stored"}, 422)


def create_app() -> FastAPI:
    logging.getLogger("uvicorn.access").addFilter(redact_invites)
    docs = settings.app_env != "prod"
    app = FastAPI(
        title="Job Watcher",
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.add_exception_handler(RequestValidationError, _invalid)
    app.add_exception_handler(DataError, _unstorable)
    # The last one added runs first.
    app.add_middleware(OriginMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts, www_redirect=False
    )
    app.add_middleware(SecurityHeadersMiddleware)
    # Every route but the public ones needs a session; tests/test_auth_api.py checks each.
    for module in (auth, invites, users, vacancies, profiles, runs):
        app.include_router(module.router)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if settings.app_env == "e2e":  # test-only routes; in any other mode they don't exist (404)
        from app.e2e import mount_e2e

        mount_e2e(app)

    if settings.frontend_dist:  # Docker and e2e; last, since it is a catch-all
        mount_spa(app, settings.frontend_dist)
    return app


app = create_app()
