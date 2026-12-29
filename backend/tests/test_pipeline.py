"""run_once behaviour beyond the e2e spec: lifecycle, reposts, decisions, source state.
Unmarked (not e2e) so the unit gate covers app/pipeline.py."""

import asyncio
import re
import time
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import event, func, select
from sqlalchemy.dialects import postgresql

from app import models
from app.config import settings
from app.filters.engine import evaluate
from app.filters.profile import FilterProfile
from app.models import FilterDecision, FilterProfileRow, ScrapeRun, Source, Vacancy
from app.pipeline import _columns, error_summary, run_once
from app.scrapers.base import VacancyDTO
from app.scrapers.dou import DouScraper
from app.scrapers.registry import all_scrapers
from app.services import decision_cache
from app.services.decision_cache import row_dto
from app.sources_config import SourcesFile, load_sources
from tests.pipeline_helpers import DOU_ITEM, FixtureFetcher, copy_item, drop_item, open_feed, run


def with_second_dou(enabled: bool = True) -> SourcesFile:
    """sources.yaml plus a second DouScraper source, listed first (so it runs first)."""
    cfg = load_sources()
    dou_src = next(s for s in cfg.sources if s.name == "dou-frontend")
    extra = dou_src.model_copy(update={"name": "dou-python", "params": {"category": "Python"}})
    extra.enabled = enabled
    return cfg.model_copy(update={"sources": [extra, *cfg.sources]})


def dou(db, ext_id: str) -> Vacancy:
    return db.scalar(select(Vacancy).where(Vacancy.source == "dou", Vacancy.external_id == ext_id))


@pytest.fixture(autouse=True)
def dou_lists_every_job(request, monkeypatch):
    """These tests edit the DOU feed to make a job disappear; the real one lists the newest only."""
    if "real_listing" not in request.fixturenames:
        monkeypatch.setattr(DouScraper, "complete_listing", True)


@pytest.fixture
def real_listing():
    """Opts out of dou_lists_every_job."""


def test_a_list_of_the_newest_jobs_closes_and_links_nothing(db, real_listing):
    run(db)
    for _ in range(3):  # DOU_ITEM scrolled off, a job with the same title and company came in
        run(db, edit={"dou-frontend": lambda xml: xml.replace(DOU_ITEM, "999999")})
    assert (dou(db, DOU_ITEM).missed_runs, dou(db, DOU_ITEM).closed_at) == (0, None)
    assert dou(db, "999999").reposted_from is None


def test_which_sources_list_every_job(real_listing):
    whole = {c.name for c in all_scrapers().values() if c.complete_listing}
    assert whole == {"djinni", "happymonday"}


def test_unnamed_employers_with_the_same_title_are_not_duplicates():
    def key(ext_id: str, company: str = "") -> str:
        v = VacancyDTO(
            source="happymonday", external_id=ext_id, url="u", title="Dev", company=company
        )
        return _columns(v)["dedupe_key"]

    assert key("1") != key("2")
    assert key("1", "Acme") == key("2", "Acme")


def test_failing_source_is_recorded_and_penalises_nothing(db):
    run(db)
    run(db, broken={"dou-frontend"})
    run(db, broken={"dou-frontend"})
    assert all(v.missed_runs == 0 and v.closed_at is None for v in db.scalars(select(Vacancy)))
    src = db.scalar(select(Source).where(Source.name == "dou-frontend"))
    assert (src.kind, src.last_status, src.last_error) == ("dou", "error", "layout changed")
    assert src.last_run_at is not None
    runs = db.scalars(
        select(ScrapeRun).where(ScrapeRun.source_id == src.id).order_by(ScrapeRun.id)
    ).all()
    assert [r.error for r in runs] == [None, "layout changed", "layout changed"]
    assert all(r.finished_at for r in runs) and runs[0].found_count == 12
    ok = db.scalar(select(Source).where(Source.name == "djinni-javascript"))
    assert (ok.last_status, ok.last_error) == ("ok", None)


def test_vacancy_missing_two_runs_is_closed(db):
    run(db)
    gone = {"dou-frontend": drop_item(DOU_ITEM)}
    assert run(db, edit=gone).per_source["dou-frontend"] == (11, 0)
    v = dou(db, DOU_ITEM)
    assert (v.missed_runs, v.closed_at) == (1, None)
    run(db, edit=gone)
    v = dou(db, DOU_ITEM)
    assert v.missed_runs == 2 and v.closed_at is not None
    assert db.scalar(select(func.count()).where(Vacancy.closed_at.is_not(None))) == 1
    run(db)  # seen again: reopened
    v = dou(db, DOU_ITEM)
    assert (v.missed_runs, v.closed_at) == (0, None)


def test_empty_source_penalises_nothing(db):
    run(db)
    summary = run(
        db, edit={"dou-frontend": lambda xml: re.sub(r"<item>.*</item>", "", xml, flags=re.S)}
    )
    assert summary.per_source["dou-frontend"] == (0, 0) and "dou-frontend" not in summary.errors
    assert all(v.missed_runs == 0 for v in db.scalars(select(Vacancy)))


def test_failed_sibling_source_of_the_same_kind_penalises_nothing(db):
    cfg = with_second_dou()
    run(db, cfg)
    gone = {"dou-frontend": drop_item(DOU_ITEM)}
    for _ in range(2):  # the failing sibling runs first; the last source alone must not decide
        summary = run(db, cfg, broken={"dou-python"}, edit=gone)
        assert "dou-python" in summary.errors
    assert (dou(db, DOU_ITEM).missed_runs, dou(db, DOU_ITEM).closed_at) == (0, None)


def test_disabled_source_of_the_same_kind_penalises_nothing(db):
    run(db)
    for _ in range(2):  # nobody looked for the disabled source's vacancies: unknown, not gone
        run(db, with_second_dou(enabled=False), edit={"dou-frontend": drop_item(DOU_ITEM)})
    assert dou(db, DOU_ITEM).missed_runs == 0


def test_ui_disabled_source_of_the_same_kind_penalises_nothing(db):
    cfg = with_second_dou()
    run(db, cfg)
    db.scalar(select(Source).where(Source.name == "dou-python")).enabled = False  # UI toggle
    db.commit()
    for _ in range(2):  # dou-python switched off: its vacancies are unknown, not gone
        summary = run(db, cfg, edit={"dou-frontend": drop_item(DOU_ITEM)})
        assert "dou-python" not in summary.per_source
    assert (dou(db, DOU_ITEM).missed_runs, dou(db, DOU_ITEM).closed_at) == (0, None)


def test_skipped_source_of_the_same_kind_penalises_nothing(db):
    cfg = with_second_dou()
    run(db, cfg)
    for _ in range(2):  # dou-python skipped by `only`: its vacancies are unknown, not gone
        fetcher = FixtureFetcher(cfg, edit={"dou-frontend": drop_item(DOU_ITEM)})
        summary = asyncio.run(run_once(db, cfg, fetcher, only={"dou-frontend"}))
        assert set(summary.per_source) == {"dou-frontend"}
    assert (dou(db, DOU_ITEM).missed_runs, dou(db, DOU_ITEM).closed_at) == (0, None)
    skipped = db.scalar(select(Source).where(Source.name == "dou-python"))
    assert db.scalar(select(func.count()).where(ScrapeRun.source_id == skipped.id)) == 1


def test_only_still_closes_a_fully_run_kind(db):
    cfg = load_sources()
    run(db, cfg)
    for _ in range(2):  # every dou source ran: a gone vacancy closes; skipped djinni is untouched
        fetcher = FixtureFetcher(cfg, edit={"dou-frontend": drop_item(DOU_ITEM)})
        asyncio.run(run_once(db, cfg, fetcher, only={"dou-frontend"}))
    v = dou(db, DOU_ITEM)
    assert v.missed_runs == 2 and v.closed_at is not None
    djinni = db.scalars(select(Vacancy).where(Vacancy.source == "djinni")).all()
    assert djinni and all(d.missed_runs == 0 for d in djinni)


def test_error_is_one_bounded_line(db):
    class Noisy(FixtureFetcher):
        async def get_text(self, url, params=None):
            raise RuntimeError("bad page\n" + "x" * 2000)

    cfg = load_sources()
    summary = asyncio.run(run_once(db, cfg, Noisy(cfg)))
    err = summary.errors["dou-frontend"]
    assert "\n" not in err and len(err) <= 500 and err.startswith("bad page")


def test_repost_keeps_original_first_seen(db, monkeypatch):
    t0 = datetime(2026, 12, 1, 9)
    monkeypatch.setattr(models, "fake_now", lambda: t0)
    run(db)
    monkeypatch.setattr(models, "fake_now", lambda: t0 + timedelta(days=3))
    summary = run(db, edit={"dou-frontend": lambda xml: xml.replace(DOU_ITEM, "999999")})
    assert summary.per_source["dou-frontend"] == (12, 1)
    original, repost = dou(db, DOU_ITEM), dou(db, "999999")
    assert repost.reposted_from == original.id
    assert repost.first_seen_at == original.first_seen_at == t0
    assert repost.last_seen_at == t0 + timedelta(days=3)


def test_live_postings_with_same_key_are_not_linked(db):
    run(db)
    both = {"dou-frontend": lambda xml: xml.replace("</channel>", copy_item(xml) + "</channel>")}
    run(db, edit=both)
    assert dou(db, "999999").reposted_from is None


def test_duplicate_item_in_one_run_is_stored_once(db):
    twice = {
        "dou-frontend": lambda xml: xml.replace(
            "</channel>", copy_item(xml, DOU_ITEM) + "</channel>"
        )
    }
    assert run(db, edit=twice).per_source["dou-frontend"] == (12, 12)


def test_active_profile_stores_decisions_and_hides_mismatches(user, db):
    p = {"categories": ["backend"]}
    active = FilterProfileRow(user_id=user.id, name="backend", profile=p, is_active=True)
    db.add(active)
    db.add(FilterProfileRow(user_id=user.id, name="off", profile={}, is_active=False))
    db.commit()
    summary = run(db)
    decisions = db.scalars(select(FilterDecision)).all()
    assert len(decisions) == 23 and {d.profile_id for d in decisions} == {active.id}
    assert summary.hidden > 0 and summary.visible + summary.hidden == 23
    assert summary.hidden == sum(not d.visible for d in decisions)
    assert all(d.results and d.profile_version == 1 for d in decisions)
    run(db)  # re-evaluation updates in place
    assert db.scalar(select(func.count()).select_from(FilterDecision)) == 23


def test_stored_rows_re_evaluate_to_the_scrape_time_decision(make_user, db):
    """The list re-evaluates stored rows (ADR 0007): enriched values read back as explicit must
    give the decision the pipeline made from the parsed DTO."""
    profiles = [
        {"categories": ["frontend"], "seniority": ["senior"], "english_level": "B2"},
        {"must_have": {"keywords": ["angular", "react"]}, "salary": {"min": 3000},
         "employment_types": ["full-time"], "work_format": {"my_locations": ["Kyiv"]}},
    ]  # fmt: skip
    for i, p in enumerate(profiles):
        owner = make_user(f"u{i}@x.io")
        db.add(FilterProfileRow(user_id=owner.id, name=f"p{i}", profile=p, is_active=True))
    db.commit()
    run(db)
    decisions = db.scalars(select(FilterDecision)).all()
    assert len(decisions) == 46
    for d in decisions:
        v, row = db.get(Vacancy, d.vacancy_id), db.get(FilterProfileRow, d.profile_id)
        assert v is not None and row is not None
        again = evaluate(
            FilterProfile.model_validate(row.profile), row_dto(v), rates=settings.rates,
            now=d.evaluated_at, first_seen_at=v.first_seen_at,
        )  # fmt: skip
        stored = {(r["filter"], r["verdict"]) for r in d.results}
        assert (again.visible, again.score) == (d.visible, d.score), v.title
        assert {(r.filter, r.verdict) for r in again.results} == stored, v.title


def test_run_clears_the_list_cache(db):
    """Under a frozen clock a rewritten row keeps its last_seen_at: only the clear saves it."""
    decision_cache._cache["stale"] = {}
    run(db)
    assert not decision_cache._cache


def test_cache_is_cleared_even_if_evaluation_fails(db, monkeypatch):
    """The clear comes right after the lifecycle commit, before the filter step."""

    def boom(*_a, **_k):
        raise RuntimeError("engine down")

    from app import pipeline

    monkeypatch.setattr(pipeline, "_evaluate", boom)
    decision_cache._cache["stale"] = {}
    with pytest.raises(RuntimeError, match="engine down"):
        run(db)
    assert not decision_cache._cache


def test_unknown_scraper_fails_only_its_source(db):
    cfg = load_sources()
    bad = cfg.sources[0].model_copy(update={"name": "nope", "scraper": "NopeScraper"})
    off = bad.model_copy(update={"name": "nope-off", "enabled": False})
    summary = run(db, cfg.model_copy(update={"sources": [bad, off, *cfg.sources]}))
    assert summary.errors == {"nope": "unknown scraper 'NopeScraper'"}
    assert summary.per_source == {"dou-frontend": (12, 12), "djinni-javascript": (11, 11)}
    assert db.scalar(select(Source).where(Source.name == "nope")) is None


def test_invalid_stored_profile_is_skipped_not_fatal(user, make_user, db, caplog):
    run(db)
    p, other = {"seniority": ["wizard"]}, make_user("b@x.io")
    bad = FilterProfileRow(user_id=user.id, name="bad", profile=p, is_active=True)
    good = FilterProfileRow(user_id=other.id, name="good", profile={}, is_active=True)
    db.add_all([bad, good])
    db.commit()
    run(db, edit={"dou-frontend": drop_item(DOU_ITEM)})
    assert "is invalid" in caplog.text and "wizard" not in caplog.text  # rules are private
    assert {d.profile_id for d in db.scalars(select(FilterDecision))} == {good.id}
    db.expire_all()
    assert dou(db, DOU_ITEM).missed_runs == 1  # lifecycle committed


def test_lifecycle_is_committed_even_if_evaluation_fails(db, monkeypatch):
    from app import pipeline

    run(db)

    def boom(*a: object, **k: object) -> int:
        raise RuntimeError("engine bug")

    monkeypatch.setattr(pipeline, "_evaluate", boom)
    with pytest.raises(RuntimeError, match="engine bug"):
        run(db, edit={"dou-frontend": drop_item(DOU_ITEM)})
    db.rollback()
    assert dou(db, DOU_ITEM).missed_runs == 1


@pytest.mark.parametrize(
    ("gap", "linked"),
    [(timedelta(days=30), True), (timedelta(days=30, seconds=1), False)],
)
def test_repost_window_is_30_days(db, monkeypatch, gap, linked):
    t0 = datetime(2026, 12, 1, 9)
    monkeypatch.setattr(models, "fake_now", lambda: t0)
    run(db)
    monkeypatch.setattr(models, "fake_now", lambda: t0 + gap)
    run(db, edit={"dou-frontend": lambda xml: xml.replace(DOU_ITEM, "999999")})
    repost = dou(db, "999999")
    assert (repost.reposted_from is not None) == linked
    assert repost.first_seen_at == (t0 if linked else t0 + gap)


def test_repost_is_not_linked_to_an_original_live_in_a_later_source(db):
    cfg = with_second_dou()  # dou-python runs first, dou-frontend second
    run(db, cfg)
    run(db, cfg, edit={"dou-python": lambda xml: xml.replace(DOU_ITEM, "999999")})
    assert dou(db, "999999").reposted_from is None  # DOU_ITEM is still live in dou-frontend


@pytest.mark.parametrize("kw", [{"broken": {"dou-frontend"}}, {"only": {"dou-python"}}])
def test_repost_is_not_linked_while_a_sibling_source_did_not_answer(db, kw):
    cfg = with_second_dou()
    run(db, cfg)
    rename = {"dou-python": lambda xml: xml.replace(DOU_ITEM, "999999")}
    if "only" in kw:
        asyncio.run(run_once(db, cfg, FixtureFetcher(cfg, edit=rename), only=kw["only"]))
    else:
        run(db, cfg, edit=rename, **kw)
    assert dou(db, "999999").reposted_from is None  # DOU_ITEM may still be live there


def test_invalid_profile_loses_its_old_decisions(user, db):
    p = FilterProfileRow(user_id=user.id, name="p", profile={}, is_active=True)
    db.add(p)
    db.commit()
    run(db)
    assert db.scalar(select(func.count()).select_from(FilterDecision)) > 0
    p.profile = {"seniority": ["wizard"]}
    db.commit()
    run(db)
    assert db.scalar(select(func.count()).select_from(FilterDecision)) == 0


def test_error_text_loses_control_and_bidi_characters(db):
    class Evil(FixtureFetcher):
        async def get_text(self, url, params=None):
            raise RuntimeError("bad\x1b[31m page\u202e\x07")

    cfg = load_sources()
    err = asyncio.run(run_once(db, cfg, Evil(cfg))).errors["dou-frontend"]
    assert err == "bad [31m page"


def test_category_and_salary_period_are_stored(db):
    """The list re-evaluates stored rows (ADR 0007): both are inputs of the engine."""
    run(db)
    v = dou(db, DOU_ITEM)
    assert v.category == "Front End"
    periods = set(db.scalars(select(Vacancy.salary_period).where(Vacancy.salary_min.is_not(None))))
    assert periods == {"month"}
    assert db.scalar(select(Vacancy.salary_period).where(Vacancy.salary_min.is_(None))) is None


def test_columns_keep_hourly_period_and_cap_category():
    dto = VacancyDTO(
        source="dou", external_id="1", url="https://x", title="Dev",
        salary_min=40, salary_currency="USD", salary_period="hour", category="x" * 500,
    )  # fmt: skip
    cols = _columns(dto)
    assert cols["salary_period"] == "hour"
    assert cols["category"] == "x" * 100


def test_error_summary_is_short_and_has_no_urls():
    req = httpx.Request("GET", "https://djinni.co/jobs/?primary_keyword=JavaScript&token=x")
    resp = httpx.Response(500, request=req)
    exc = httpx.HTTPStatusError(
        f"Server error '500' for url '{req.url}'", request=req, response=resp
    )
    assert error_summary(exc) == "HTTP 500"
    assert error_summary(ValueError("bad page at https://dou.ua/x?y=1 \n now")) == (
        "bad page at <url> now"
    )
    assert error_summary(ValueError("robots.txt denies djinni.co/jobs/?k=JS")) == (
        "robots.txt denies <url>"
    )
    assert error_summary(ValueError()) == "ValueError"
    assert len(error_summary(ValueError("x" * 9000))) == 500
    t0 = time.perf_counter()
    for junk in ("a-" * 100_000, "a." * 100_000):
        assert len(error_summary(ValueError(junk))) <= 500
    assert time.perf_counter() - t0 < 1  # uncapped, these took tens of seconds


def test_active_profiles_are_locked_against_deletion(user, db):
    """A delete by one user must wait for the commit, not fail everyone's decisions."""
    seen: list[str] = []
    event.listen(
        db,
        "do_orm_execute",
        lambda s: seen.append(str(s.statement.compile(dialect=postgresql.dialect()))),
    )
    run(db)
    assert any("FROM filter_profiles" in q and q.endswith("FOR KEY SHARE") for q in seen)


@pytest.mark.parametrize(
    ("profile", "told"),
    [({"miltech_mode": "show"}, 22), ({}, 20)],  # {}: saved before the miltech filter existed
    ids=["miltech-shown", "miltech-hidden-by-default"],
)
def test_run_notifies_only_new_jobs(user, db, monkeypatch, profile, told):
    """Real message building, faked sending: counts what a catch-all profile is told."""
    from app.services import notifier

    p = {"name": "all", **profile}
    db.add(FilterProfileRow(user_id=user.id, name="all", notify=True, profile=p))
    user.telegram_chat_id = 42
    db.commit()
    got: list[int] = []

    async def fake(_db, rows, *, seen_since):
        texts = notifier._messages(_db, rows, seen_since)
        got.append(int(texts[0][2].split(": ")[1].split()[0]) if texts else 0)

    monkeypatch.setattr(notifier, "notify", fake)
    run(db)
    jobs = select(func.count(func.distinct(Vacancy.dedupe_key)))
    assert db.scalar(jobs) == 22  # 23 rows: one job is on both sources
    assert got[0] == told
    run(db)
    twin = {"dou-frontend": lambda xml: xml.replace("</channel>", copy_item(xml) + "</channel>")}
    run(db, edit=twin)  # a new id for a job already on the board
    other = copy_item(open_feed(), "888888").replace("Senior II", "Staff")
    run(db, edit={"dou-frontend": lambda xml: xml.replace("</channel>", other + "</channel>")})
    run(db, edit={"dou-frontend": drop_item(DOU_ITEM)})
    run(db, edit={"dou-frontend": drop_item(DOU_ITEM)})  # DOU_ITEM closed
    run(db, edit={"dou-frontend": lambda xml: xml.replace(DOU_ITEM, "777777")})  # a repost
    assert got[1:] == [0, 0, 1, 0, 0, 0]
    assert dou(db, "777777").reposted_from is not None  # stored, but not announced again
