"""Scheduler: due times, batching, no overlapping runs, lifespan wiring. Fake clock, no sleeps."""

import asyncio
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import fetchers, main
from app.config import settings
from app.models import Source
from app.services import decision_cache, scheduler
from app.services.scheduler import RunInProgress, Scheduler, exclusive, run_sources
from app.sources_config import SourcesFile, load_sources

T0 = datetime(2026, 1, 1, 12, 0)
MIN = timedelta(minutes=1)


def cfg_with(**overrides: dict[str, object]) -> SourcesFile:
    """sources.yaml (dou-frontend, djinni-javascript on; linkedin-alerts off), per-source edits."""
    cfg = load_sources()
    srcs = [s.model_copy(update=overrides.get(s.name.replace("-", "_"), {})) for s in cfg.sources]
    return cfg.model_copy(update={"sources": srcs})


class Clock:
    def __init__(self) -> None:
        self.t = T0

    def __call__(self) -> datetime:
        return self.t


class Runs:
    def __init__(self, clock: Clock, error: Exception | None = None) -> None:
        self.calls: list[set[str]] = []
        self.clock, self.error = clock, error

    async def __call__(self, names: set[str]) -> None:
        self.calls.append(names)
        self.clock.t += 3 * MIN  # the run takes 3 minutes
        if self.error:
            raise self.error


def make(
    last_runs: dict[str, datetime | None] | None = None,
    cfg: SourcesFile | None = None,
    error: Exception | None = None,
) -> tuple[Scheduler, Clock, Runs]:
    clock = Clock()
    runs = Runs(clock, error)
    s = Scheduler(cfg or load_sources(), runs, last_runs or {}, now=clock, rand=lambda: 0.5)
    return s, clock, runs


def test_first_run_due_at_last_run_plus_interval_plus_jitter():
    s, _, _ = make({"dou-frontend": T0 - 10 * MIN, "djinni-javascript": T0})
    assert s.due["dou-frontend"] == T0 + 52.5 * MIN  # -10 + 60 + 0.5 * 5
    assert s.due["djinni-javascript"] == T0 + 62.5 * MIN


def test_never_run_source_is_due_at_now_plus_jitter():
    s, _, runs = make()
    assert s.due["dou-frontend"] == T0 + 2.5 * MIN
    assert asyncio.run(s.tick()) == 150  # nothing due yet: sleep until it is
    assert runs.calls == []


def test_overdue_source_is_due_at_now_plus_jitter():
    s, _, _ = make({"dou-frontend": T0 - 200 * MIN})  # server was down longer than the interval
    assert s.due["dou-frontend"] == T0 + 2.5 * MIN


def test_per_source_interval_override():
    cfg = cfg_with(dou_frontend={"interval_minutes": 10})
    s, _, _ = make({"dou-frontend": T0, "djinni-javascript": T0}, cfg)
    assert s.due["dou-frontend"] == T0 + 12.5 * MIN
    assert s.due["djinni-javascript"] == T0 + 62.5 * MIN


def test_due_sources_batched_and_disabled_never_run():
    s, clock, runs = make()
    assert "linkedin-alerts" not in s.due
    clock.t += 3 * MIN
    asyncio.run(s.tick())
    assert runs.calls == [{"dou-frontend", "djinni-javascript"}]


def test_due_source_brings_its_same_kind_siblings():
    cfg = load_sources()
    dou = next(x for x in cfg.sources if x.name == "dou-frontend")
    extra = dou.model_copy(update={"name": "dou-python", "params": {"category": "Python"}})
    cfg = cfg.model_copy(update={"sources": [extra, *cfg.sources]})
    s, clock, runs = make({"dou-python": T0, "djinni-javascript": T0}, cfg)  # dou-frontend: new
    clock.t += 3 * MIN
    asyncio.run(s.tick())
    assert runs.calls == [{"dou-frontend", "dou-python"}]  # djinni not due, dou-python is a sibling
    assert s.due["dou-python"] > clock.t  # the sibling was rescheduled too


def test_next_run_from_finish_time():
    s, clock, runs = make()
    clock.t += 3 * MIN
    sleep_for = asyncio.run(s.tick())
    finished = T0 + 6 * MIN
    assert clock.t == finished
    assert s.due == {n: finished + 62.5 * MIN for n in ("dou-frontend", "djinni-javascript")}
    assert sleep_for == 62.5 * 60


def test_run_in_progress_retries_in_60s_and_stays_due():
    s, clock, _ = make(error=RunInProgress())
    clock.t += 3 * MIN
    before = dict(s.due)
    assert asyncio.run(s.tick()) == 60
    assert s.due == before


def test_failing_run_is_logged_and_rescheduled(caplog: pytest.LogCaptureFixture):
    s, clock, runs = make(error=RuntimeError("boom"))
    clock.t += 3 * MIN
    assert asyncio.run(s.tick()) == 62.5 * 60
    assert "scheduled run" in caplog.text and "boom" in caplog.text
    clock.t += 63 * MIN
    asyncio.run(s.tick())
    assert len(runs.calls) == 2


def test_no_enabled_sources_idles():
    cfg = load_sources()
    cfg = cfg.model_copy(update={"sources": [s for s in cfg.sources if not s.enabled]})
    s, _, _ = make(cfg=cfg)
    assert asyncio.run(s.tick()) == 60


def test_run_forever_notices_a_due_source_soon_after_the_machine_slept():
    s, clock, runs = make()  # both due at T0 + 2.5 min
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        if len(slept) == 5:
            raise asyncio.CancelledError
        clock.t += timedelta(seconds=seconds)
        if len(slept) == 4:  # suspended mid-wait: the wall clock moves on, the timer does not
            assert len(runs.calls) == 1
            clock.t += 90 * MIN

    s.sleep = sleep
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(s.run_forever())
    assert slept == [60, 60, 30, 60, 60]  # short steps, exact when a source is nearly due
    assert len(runs.calls) == 2  # the overdue run started on the first check after waking


def test_exclusive_blocks_second_entry_and_releases_on_exception():
    with pytest.raises(ValueError), exclusive():
        with pytest.raises(RunInProgress), exclusive():
            pass
        raise ValueError
    with exclusive():  # released
        pass


def test_run_sources_raises_while_busy(db: Session):
    cfg = load_sources()
    with exclusive(), pytest.raises(RunInProgress):
        asyncio.run(run_sources(db, cfg, fetchers.FixtureFetcher(cfg)))


def test_manual_run_reschedules_the_sources_it_ran(db: Session, monkeypatch: pytest.MonkeyPatch):
    s, clock, _ = make()
    monkeypatch.setattr(scheduler, "_current", s)
    cfg = load_sources()
    clock.t += 30 * MIN
    asyncio.run(run_sources(db, cfg, fetchers.FixtureFetcher(cfg), only={"dou-frontend"}))
    assert s.due["dou-frontend"] == T0 + 92.5 * MIN  # 30 + 60 + 2.5
    assert s.due["djinni-javascript"] == T0 + 2.5 * MIN  # not run: unchanged
    asyncio.run(run_sources(db, cfg, fetchers.FixtureFetcher(cfg)))  # all enabled sources
    assert s.due["djinni-javascript"] == T0 + 92.5 * MIN
    assert "linkedin-alerts" not in s.due


def use_db(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """scheduled_run on `db` (left open: the test still needs it) and fixture pages."""

    class NoClose:
        def __enter__(self) -> Session:
            return db

        def __exit__(self, *_: object) -> None:
            pass

    monkeypatch.setattr(scheduler, "_fetcher", fetchers.FixtureFetcher(load_sources()))
    monkeypatch.setattr(scheduler, "SessionLocal", NoClose)


def test_scheduled_run_and_build_scheduler_wiring(db: Session, monkeypatch: pytest.MonkeyPatch):
    use_db(db, monkeypatch)
    summary = asyncio.run(scheduler.scheduled_run({"dou-frontend"}))
    assert summary is not None and set(summary.per_source) == {"dou-frontend"}

    ran = db.query(Source).filter_by(name="dou-frontend").one().last_run_at
    s = scheduler.build_scheduler()
    assert s.run is scheduler.scheduled_run
    assert ran is not None and ran + 60 * MIN <= s.due["dou-frontend"] <= ran + 65 * MIN


def test_scheduled_run_drops_sources_switched_off_in_the_ui(
    db: Session, monkeypatch: pytest.MonkeyPatch
):
    use_db(db, monkeypatch)
    db.add(Source(name="dou-frontend", kind="dou", enabled=False))
    db.commit()
    cleared: list[None] = []
    monkeypatch.setattr(decision_cache, "clear", lambda: cleared.append(None))

    assert asyncio.run(scheduler.scheduled_run({"dou-frontend"})) is None
    assert cleared == []  # nothing ran, the list keeps its cached decisions

    summary = asyncio.run(scheduler.scheduled_run({"dou-frontend", "djinni-javascript"}))
    assert summary is not None and set(summary.per_source) == {"djinni-javascript"}


@pytest.mark.parametrize(("env", "started"), [("e2e", False), ("dev", True)])
def test_lifespan_starts_scheduler_except_in_e2e(
    monkeypatch: pytest.MonkeyPatch, env: str, started: bool
):
    calls: list[str] = []

    class FakeScheduler:
        async def run_forever(self) -> None:
            calls.append("run")
            await asyncio.Event().wait()  # until cancelled on shutdown

    monkeypatch.setattr(settings, "app_env", env)
    monkeypatch.setattr(scheduler, "_current", None)
    monkeypatch.setattr(scheduler, "build_scheduler", FakeScheduler)
    with TestClient(main.app) as c:
        assert c.get("/api/health").status_code == 200
    assert calls == (["run"] if started else [])


def test_lifespan_survives_a_scheduler_that_cannot_start(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    def broken() -> Scheduler:
        raise RuntimeError("no such table: sources")

    monkeypatch.setattr(settings, "app_env", "dev")
    monkeypatch.setattr(scheduler, "_current", None)
    monkeypatch.setattr(scheduler, "build_scheduler", broken)
    with TestClient(main.app) as c:
        assert c.get("/api/health").status_code == 200
    assert "scheduler not started" in caplog.text and "no such table" in caplog.text


def test_shared_fetcher_is_one_instance_until_closed(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(scheduler, "_fetcher", None)
    first = scheduler.shared_fetcher()
    assert isinstance(first, fetchers.PoliteFetcher)
    assert scheduler.shared_fetcher() is first
    asyncio.run(scheduler.close_shared_fetcher())
    assert scheduler._fetcher is None
    asyncio.run(scheduler.close_shared_fetcher())  # nothing to close: no error
    second = scheduler.shared_fetcher()
    assert second is not first
    asyncio.run(scheduler.close_shared_fetcher())
