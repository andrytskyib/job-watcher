import asyncio
import contextlib
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import profiles, runs, vacancies
from app.config import settings
from app.services import scheduler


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


app = FastAPI(title="Job Watcher", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"]
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
app.include_router(vacancies.router)
app.include_router(profiles.router)
app.include_router(runs.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


if settings.app_env == "e2e":  # test-only routes; in any other mode they don't exist (404)
    from app.e2e import mount_e2e

    mount_e2e(app)


if settings.frontend_dist:  # Docker and e2e; last, since it is a catch-all
    mount_spa(app, settings.frontend_dist)
