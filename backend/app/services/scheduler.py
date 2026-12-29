"""In-process scheduler: one asyncio task (started by main.py's lifespan) runs due sources.

Each enabled source is due at max(last_run_at + interval, now) + jitter, so after a restart
or `--reload` it waits 0..jitter_minutes before scraping, even when overdue. Due sources run
together in one run_once call.
Runs never overlap within the server process: the scheduler and the API both go through
run_sources(). CLI runs (another process) are not guarded."""

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.fetchers import PoliteFetcher
from app.models import Source, utcnow
from app.pipeline import RunSummary, run_once, switched_off
from app.scrapers.base import Fetcher
from app.sources_config import SourcesFile, load_sources

BUSY_RETRY_SECONDS = 60.0
MAX_SLEEP_SECONDS = 60.0  # timers stop while the machine sleeps, so re-read the clock often
_random = random.SystemRandom().random  # SystemRandom: no bandit B311

log = logging.getLogger(__name__)


class RunInProgress(Exception):
    """Another run is going; this one did not start."""


# A plain flag, not asyncio.Lock: a lock binds to one event loop (TestClient, CLI, uvicorn).
# ponytail: holds within one process only (one uvicorn worker; `app.cli` runs are not guarded);
# a DB or file lock if that ever matters.
_busy = False
_current: "Scheduler | None" = None  # the app's scheduler, set by start()
_fetcher: PoliteFetcher | None = None  # see shared_fetcher()


def shared_fetcher() -> PoliteFetcher:
    """One fetcher per process, so its per-host delay, robots and response caches hold across
    scheduled and API runs. Built on first use: User-Agent / delay changes apply on restart."""
    global _fetcher
    if _fetcher is None:
        _fetcher = PoliteFetcher.from_config(load_sources())
        log.info(
            "fetcher: User-Agent %r, %s s between requests", _fetcher.user_agent, _fetcher.min_delay
        )
    return _fetcher


async def close_shared_fetcher() -> None:
    global _fetcher
    if _fetcher is not None:
        await _fetcher.aclose()
        _fetcher = None


# e2e mode (app/e2e.py) swaps this for a per-worker lock: run_sources looks it up by name.
@contextmanager
def exclusive() -> Iterator[None]:
    global _busy
    if _busy:
        raise RunInProgress
    _busy = True
    try:
        yield
    finally:
        _busy = False


def next_run_at(name: str) -> datetime | None:
    """When the running scheduler will next run `name`; None with no scheduler or not scheduled."""
    return _current.due.get(name) if _current is not None else None


async def run_sources(
    db: Session, cfg: SourcesFile, fetcher: Fetcher, only: set[str] | None = None
) -> RunSummary:
    with exclusive():
        summary = await run_once(db, cfg, fetcher, only)
    if _current is not None:  # push back these sources' next run; tick also does after a failure
        _current.reschedule(only if only is not None else {s.name for s in cfg.sources})
    return summary


class Scheduler:
    def __init__(
        self,
        cfg: SourcesFile,
        run: Callable[[set[str]], Awaitable[object]],
        last_runs: Mapping[str, datetime | None],
        *,
        now: Callable[[], datetime] = utcnow,
        sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
        rand: Callable[[], float] = _random,
    ) -> None:
        self.cfg, self.run, self.now, self.sleep, self.rand = cfg, run, now, sleep, rand
        self.interval = {
            s.name: timedelta(minutes=s.interval_minutes or cfg.defaults.interval_minutes)
            for s in cfg.sources
            if s.enabled
        }
        self.kind = {s.name: s.scraper for s in cfg.sources if s.enabled}
        start = now()
        self.due = {
            name: (start if last is None else max(last + iv, start)) + self._jitter()
            for name, iv in self.interval.items()
            for last in [last_runs.get(name)]
        }

    def reschedule(self, names: set[str]) -> None:
        """Next run of each known (enabled) source in `names` = now + interval + jitter."""
        for n in names & self.due.keys():
            self.due[n] = self.now() + self.interval[n] + self._jitter()

    def _jitter(self) -> timedelta:
        return timedelta(minutes=self.rand() * self.cfg.defaults.jitter_minutes)

    async def tick(self) -> float:
        """Runs every due source in one call; returns the seconds to sleep."""
        due = {n for n, at in self.due.items() if at <= self.now()}
        # A due source brings its enabled siblings of the same kind: run_once closes a kind's
        # vacancies only when every source of it ran (unknown != missing).
        kinds = {self.kind[n] for n in due}
        names = {n for n, k in self.kind.items() if k in kinds}
        if names:
            try:
                await self.run(names)
            except RunInProgress:
                log.info("a run is in progress; retrying %s later", sorted(names))
                return BUSY_RETRY_SECONDS
            except Exception:
                log.exception("scheduled run of %s failed", sorted(names))
            self.reschedule(names)  # also after a failed run; run_sources covers manual runs
        if not self.due:
            return BUSY_RETRY_SECONDS  # nothing enabled; just idle
        return max(0.0, (min(self.due.values()) - self.now()).total_seconds())

    async def run_forever(self) -> None:
        while True:
            await self.sleep(min(await self.tick(), MAX_SLEEP_SECONDS))


async def scheduled_run(names: set[str]) -> RunSummary | None:
    """Production `run`: fresh config and DB session per run, the shared fetcher. Sources
    switched off in the UI are dropped; with none left nothing runs (the decision cache stays)."""
    with SessionLocal() as db:
        names = names - switched_off(db)
        if not names:
            return None
        return await run_sources(db, load_sources(), shared_fetcher(), only=names)


async def start() -> None:
    """The lifespan task: a broken DB or config logs and leaves the app serving."""
    global _current
    try:
        _current = build_scheduler()
    except Exception:
        log.exception("scheduler not started")
        return
    await _current.run_forever()


def build_scheduler() -> Scheduler:
    with SessionLocal() as db:
        last_runs = {s.name: s.last_run_at for s in db.scalars(select(Source))}
    return Scheduler(load_sources(), scheduled_run, last_runs)
