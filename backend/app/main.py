import asyncio
import contextlib
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import filters, profiles, runs, vacancies
from app.config import settings
from app.services import scheduler


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if settings.app_env == "e2e":  # e2e tests trigger runs explicitly
        try:
            yield
        finally:
            await scheduler.close_shared_fetcher()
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
app.include_router(filters.router)
app.include_router(profiles.router)
app.include_router(runs.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


if settings.app_env == "e2e":  # test-only routes; in any other mode they don't exist (404)
    from app.e2e import mount_e2e

    mount_e2e(app)  # last: it may add the SPA catch-all route
