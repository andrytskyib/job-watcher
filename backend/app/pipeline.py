"""One full run: scrapers -> normalize -> enrich -> dedupe -> store -> filter engine.
See docs/ARCHITECTURE.md. Used by the scheduler, `make run-once` and the e2e test."""

import logging
import re
from collections.abc import Set
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import httpx
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.filters.engine import evaluate
from app.filters.enrich import SENIORITY_ORDER, enrich
from app.filters.profile import FilterProfile
from app.models import FilterDecision, FilterProfileRow, ScrapeRun, Source, Vacancy, utcnow
from app.scrapers.base import Fetcher, VacancyDTO
from app.scrapers.registry import all_scrapers
from app.services import decision_cache, notifier
from app.services.dedupe import dedupe_key
from app.sources_config import SourcesFile
from app.text import safe_line

CLOSE_AFTER_MISSED_RUNS = 2
REPOST_WINDOW = timedelta(days=30)  # an original last seen longer ago is a new job
MAX_ERROR_CHARS = 500  # errors come from untrusted pages: one bounded line
# scheme://anything, or a dotted host followed by a path (dou.ua/jobs/?q=...)
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+|\b[\w-]+(?:\.[\w-]+)+/\S*", re.I)

log = logging.getLogger(__name__)


def error_summary(exc: Exception) -> str:
    """The short text the UI shows (docs/UI_DESIGN.md, Security requirements): no full URLs,
    one bounded line. The full message is in the debug traceback."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    # Cap before the regex: it is quadratic on long tokens, and the text may come from a page.
    msg = _URL.sub("<url>", str(exc)[: MAX_ERROR_CHARS * 4]) or type(exc).__name__
    return safe_line(msg)[:MAX_ERROR_CHARS]


@dataclass
class RunSummary:
    per_source: dict[str, tuple[int, int]]  # name -> (found, new)
    errors: dict[str, str]  # name -> error; one failing source never stops the others
    visible: int
    hidden: int


def switched_off(db: Session) -> set[str]:
    """Sources turned off in the UI (`Source.enabled`); the yaml's `enabled` must also be true."""
    return set(db.scalars(select(Source.name).where(Source.enabled.is_(False))))


async def run_once(
    db: Session,
    sources: SourcesFile,
    fetcher: Fetcher,
    only: Set[str] | None = None,
    *,
    notify: bool = True,
) -> RunSummary:
    """Runs every enabled source (yaml and UI), or only those named in `only`. `notify=False`
    for fixture runs: their throwaway DB makes every row new."""
    scrapers = all_scrapers()
    off = switched_off(db)
    active = [
        s
        for s in sources.sources
        if s.enabled and s.name not in off and (only is None or s.name in only)
    ]
    per_source: dict[str, tuple[int, int]] = {}
    errors: dict[str, str] = {}
    seen: dict[int, tuple[Vacancy, VacancyDTO]] = {}  # vacancy id -> row, what was scraped
    fresh: list[Vacancy] = []  # rows new in this run: repost candidates
    # scraper name -> every source of it succeeded, non-empty. A disabled or skipped (`only`)
    # source of a kind means nobody looked for its vacancies (unknown != missing), so that kind
    # never closes. Nor does a kind that lists only its newest jobs (`complete_listing`).
    # ponytail: vacancies don't record their source, so the kind is the finest scope we have.
    complete = {
        cls.name: False
        for s in sources.sources
        if s not in active and (cls := scrapers.get(s.scraper)) is not None
    }
    for src in active:
        cls = scrapers.get(src.scraper)
        if cls is None:  # a config typo fails only this source
            errors[src.name] = f"unknown scraper {src.scraper!r}"
            log.error("source %s: %s", src.name, errors[src.name])
            continue
        row = db.scalar(select(Source).where(Source.name == src.name)) or Source(name=src.name)
        row.kind, row.config = cls.name, src.params
        db.add(row)
        db.flush()
        run = ScrapeRun(source_id=row.id)
        db.add(run)
        db.commit()
        try:
            dtos = {d.external_id: d for d in await cls(fetcher).fetch(src.base_url, src.params)}
            new, rows = _store(db, cls.name, dtos)
            seen.update({v.id: (v, dtos[v.external_id]) for v in rows})
            fresh += new
            row.last_status, row.last_error = "ok", None
            run.found_count, run.new_count = len(dtos), len(new)
            per_source[src.name] = (len(dtos), len(new))
        except Exception as exc:
            msg = error_summary(exc)
            log.error("source %s failed: %s", src.name, msg)
            log.debug("source %s traceback", src.name, exc_info=exc)  # raw page text inside
            db.rollback()  # drop this source's partial work; Source/ScrapeRun are committed
            errors[src.name] = run.error = row.last_error = msg
            row.last_status = "error"
            dtos = {}
        complete[cls.name] = complete.get(cls.name, True) and src.name not in errors and bool(dtos)
        row.last_run_at = run.finished_at = utcnow()
        db.commit()

    whole = {c.name for c in scrapers.values() if c.complete_listing}
    done = {k for k, ok in complete.items() if ok and k in whole}
    _link_reposts(db, [v for v in fresh if v.source in done], seen)  # liveness known: all ran
    for kind in done:
        _mark_missing(db, kind, seen)
    db.commit()  # lifecycle updates never depend on the filter step
    decision_cache.clear()  # the list re-evaluates rewritten rows (ADR 0007)
    visible = _evaluate(db, seen)
    db.commit()
    if notify:
        await notifier.notify(db, fresh, seen_since=utcnow() - REPOST_WINDOW)  # never raises
    return RunSummary(per_source, errors, visible, len(seen) - visible)


def _store(
    db: Session, source: str, dtos: dict[str, VacancyDTO]
) -> tuple[list[Vacancy], list[Vacancy]]:
    """Upsert every DTO; returns (new rows, stored rows)."""
    now, new, rows = utcnow(), [], []
    for dto in dtos.values():
        v = db.scalar(
            select(Vacancy).where(Vacancy.source == source, Vacancy.external_id == dto.external_id)
        )
        fields = _columns(dto)
        if v is None:
            v = Vacancy(source=source, external_id=dto.external_id, first_seen_at=now)
            new.append(v)
            db.add(v)
        for k, val in fields.items():
            setattr(v, k, val)
        v.last_seen_at, v.missed_runs, v.closed_at = now, 0, None
        rows.append(v)
    db.flush()  # DB errors surface here, inside the caller's per-source try
    return new, rows


def _link_reposts(
    db: Session, fresh: list[Vacancy], seen: dict[int, tuple[Vacancy, VacancyDTO]]
) -> None:
    """A new row's original: an earlier row with the same key that no source of this run saw,
    last seen within REPOST_WINDOW. Two live postings with the same key are separate jobs, so a
    row seen anywhere in this run never counts. Called only for kinds that may close (complete
    lists, every source answered): otherwise "not seen" may just mean "not looked at". One clock
    reading for the whole run."""
    cutoff = utcnow() - REPOST_WINDOW
    for v in fresh:
        q = (
            select(Vacancy)
            .where(Vacancy.source == v.source, Vacancy.dedupe_key == v.dedupe_key)
            .where(Vacancy.last_seen_at >= cutoff)
            .order_by(Vacancy.first_seen_at, Vacancy.id)
        )
        if original := next((o for o in db.scalars(q) if o.id not in seen), None):
            v.reposted_from, v.first_seen_at = original.id, original.first_seen_at


def _columns(dto: VacancyDTO) -> dict[str, Any]:
    e = enrich(dto)
    levels = [s for s in SENIORITY_ORDER if s in e.seniority_levels]
    return {
        "url": dto.url,
        "title": dto.title,
        "company": dto.company,
        "location": dto.location,
        "description": dto.description,
        "description_is_full": dto.description_is_full,
        "tags": dto.tags,
        "industry": dto.industry,
        "published_at": dto.published_at,
        "expires_at": dto.expires_at,
        "work_format": e.work_format,
        "english_level": e.english_level,
        "experience_years": e.min_years,
        "salary_min": e.salary_min,
        "salary_max": e.salary_max,
        "salary_currency": e.salary_currency,
        "salary_period": e.salary_period,
        "category": dto.category[:100] if dto.category else None,  # untrusted, column width
        "seniority": ", ".join(levels) or None,
        "employment_type": ", ".join(sorted(e.employment_types)) or None,
        "provenance": e.provenance,
        # Two unnamed employers are not one: their jobs with the same title stay separate.
        "dedupe_key": dedupe_key(dto.company or f"{dto.source} {dto.external_id}", dto.title),
    }


def _mark_missing(db: Session, kind: str, seen: dict[int, tuple[Vacancy, VacancyDTO]]) -> None:
    """Only called when every source of `kind` answered with all its jobs: unknown != missing."""
    now = utcnow()
    open_rows = select(Vacancy).where(Vacancy.source == kind, Vacancy.closed_at.is_(None))
    for v in db.scalars(open_rows):
        if v.id not in seen:
            v.missed_runs += 1
            if v.missed_runs >= CLOSE_AFTER_MISSED_RUNS:
                v.closed_at = now


def _evaluate(db: Session, seen: dict[int, tuple[Vacancy, VacancyDTO]]) -> int:
    """Stores one FilterDecision per (seen vacancy, active profile), every user's (deactivated
    ones too), for `app.cli explain`; returns the visible count: visible under at least one
    active profile, or every seen vacancy when none is active."""
    parsed: list[tuple[int, FilterProfile]] = []
    # Locked against deletion until the commit: one user's delete must not fail the foreign key
    # and with it everyone's decisions and notifications.
    active = select(FilterProfileRow).where(FilterProfileRow.is_active)
    for p in db.scalars(active.with_for_update(read=True, key_share=True)):
        try:
            parsed.append((p.id, FilterProfile.model_validate(p.profile)))
        except ValidationError as exc:  # not its text: that quotes the user's private rules
            why = [(e["loc"], e["type"]) for e in exc.errors()]
            log.error("filter profile #%s is invalid, skipped: %s", p.id, why)
            # Its old verdicts would outlive it unchanged: an invalid profile has no decisions.
            db.execute(delete(FilterDecision).where(FilterDecision.profile_id == p.id))
    if not parsed:
        return len(seen)
    now, visible = utcnow(), 0
    for v, dto in seen.values():
        shown = False
        for pid, profile in parsed:
            d = evaluate(profile, dto, rates=settings.rates, now=now, first_seen_at=v.first_seen_at)
            shown |= d.visible
            db.merge(
                FilterDecision(
                    vacancy_id=v.id,
                    profile_id=pid,
                    visible=d.visible,
                    score=d.score,
                    results=[r.model_dump(mode="json") for r in d.results],
                    evaluated_at=now,
                    # Unused by the list (ADR 0007); #11 adds a real version if needed.
                    profile_version=1,
                )
            )
        visible += shown
    return visible
