"""GET /api/vacancies evaluates every candidate row against the working copy in the query
params, on the fly (ADR 0007): SQL narrows by the cheap view params, the engine decides."""

import hashlib
import threading
from collections import OrderedDict, defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import ColumnElement, func, or_, select

from app.config import settings
from app.db import DB
from app.filters.engine import TO_MONTH, evaluate
from app.filters.profile import Decision, FilterProfile, Verdict
from app.models import Status, Vacancy, utcnow
from app.schemas import (
    DuplicateRef,
    TabCounts,
    VacancyOut,
    VacancyPage,
    VacancyQuery,
    VacancyUpdate,
)
from app.scrapers.base import VacancyDTO

router = APIRouter(prefix="/api/vacancies", tags=["vacancies"])

_posted = func.coalesce(Vacancy.published_at, Vacancy.first_seen_at)
_DTO_FIELDS = tuple(VacancyDTO.model_fields)


def row_dto(v: Vacancy) -> VacancyDTO:
    """A stored row as engine input. Stored values are already enriched, so reading them back
    as explicit gives the same verdicts as at scrape time."""
    return VacancyDTO.model_validate({f: getattr(v, f) for f in _DTO_FIELDS})


# ponytail: per-process dict, fine for one user and one uvicorn worker. Per DB + profile + day
# (so the age filter moves on): vacancy id -> (last_seen_at it was evaluated at, decision).
# The DB is in the key because e2e workers each have their own DB with overlapping ids.
_cache: OrderedDict[str, dict[int, tuple[datetime, Decision]]] = OrderedDict()
_CACHE_PROFILES = 8
_cache_lock = threading.Lock()  # sync endpoint: requests run in the threadpool


def _decisions(
    db_url: str, profile: FilterProfile, rows: Sequence[Vacancy], now: datetime
) -> dict[int, Decision]:
    key = hashlib.sha256(f"{db_url}|{now.date()}|{profile.model_dump_json()}".encode()).hexdigest()
    with _cache_lock:
        entry = _cache.pop(key, {})
        _cache[key] = entry
        while len(_cache) > _CACHE_PROFILES:
            _cache.popitem(last=False)
    out = {}
    for v in rows:
        hit = entry.get(v.id)
        if hit is None or hit[0] != v.last_seen_at:  # the pipeline bumps it on every rewrite
            d = evaluate(
                profile, row_dto(v), rates=settings.rates, now=now, first_seen_at=v.first_seen_at
            )
            entry[v.id] = hit = (v.last_seen_at, d)
        out[v.id] = hit[1]
    return out


def _first_per_key(rows: list[Vacancy]) -> list[Vacancy]:
    """One row per dedupe_key: the oldest represents the group (per tab, after evaluation)."""
    return list({r.dedupe_key: r for r in sorted(rows, key=lambda r: -r.id)}.values())


def _monthly(r: Vacancy) -> float | None:
    x = r.salary_max if r.salary_max is not None else r.salary_min
    return None if x is None else x * TO_MONTH[r.salary_period or "month"]


def _sorted(rows: list[Vacancy], sort: str, d: dict[int, Decision]) -> list[Vacancy]:
    rows = sorted(rows, key=lambda r: (r.published_at or r.first_seen_at, r.id), reverse=True)
    if sort == "-score":
        rows.sort(key=lambda r: -d[r.id].score)
    elif sort == "date":
        rows.sort(key=lambda r: r.published_at or r.first_seen_at)
    elif sort in ("salary", "-salary"):
        # ponytail: ignores currency; add conversion if sources stop being mostly USD.
        sign = 1 if sort == "salary" else -1
        pay = [(r, _monthly(r)) for r in rows]
        rows = [r for r, p in sorted(pay, key=lambda x: (x[1] is None, sign * (x[1] or 0)))]
    return rows


def _out(r: Vacancy, d: Decision, dupes: list[Vacancy]) -> VacancyOut:
    out = VacancyOut.model_validate(r)
    out.duplicates = [DuplicateRef.model_validate(x) for x in dupes if x.id != r.id]
    out.score = d.score if d.visible else None
    out.match_reasons = [x.reason for x in d.results if x.verdict is Verdict.MATCH]
    out.unverified = d.unverified
    out.mismatch_reasons = [x.reason for x in d.results if x.hard and x.verdict is Verdict.MISMATCH]
    return out


@router.get("", response_model=VacancyPage)
def list_vacancies(params: Annotated[VacancyQuery, Query()], db: DB) -> VacancyPage:
    now, profile = utcnow(), params.to_profile()
    conds: list[ColumnElement[bool]] = []
    if params.q:
        conds.append(
            or_(
                Vacancy.title.icontains(params.q, autoescape=True),
                Vacancy.description.icontains(params.q, autoescape=True),
            )
        )
    if params.sources:
        conds.append(Vacancy.source.in_(params.sources))
    if params.status:
        conds.append(Vacancy.status.in_(params.status))
    if params.days:  # exact: the engine's age filter uses the same date
        conds.append(_posted >= now - timedelta(days=params.days))
    rows = db.scalars(select(Vacancy).where(*conds)).all()
    d = _decisions(str(db.get_bind().engine.url), profile, rows, now)

    # Filtered out ignores the default "all but hidden" exclusion; an explicit status applies.
    matches = [r for r in rows if d[r.id].visible and (params.status or r.status != Status.hidden)]
    filtered = [r for r in rows if not d[r.id].visible]
    if not params.show_duplicates:
        matches, filtered = _first_per_key(matches), _first_per_key(filtered)

    tab = matches if params.tab == "matches" else filtered
    sort = params.sort or ("-score" if params.tab == "matches" else "-date")
    if params.tab == "filtered" and sort == "-score":  # hidden vacancies have no score
        sort = "-date"
    start = (params.page - 1) * params.page_size
    page = _sorted(tab, sort, d)[start : start + params.page_size]

    dupes: dict[str, list[Vacancy]] = defaultdict(list)
    if keys := {r.dedupe_key for r in page}:
        for x in db.scalars(select(Vacancy).where(Vacancy.dedupe_key.in_(keys))):
            dupes[x.dedupe_key].append(x)
    return VacancyPage(
        items=[_out(r, d[r.id], dupes[r.dedupe_key]) for r in page],
        total=len(tab),
        counts=TabCounts(matches=len(matches), filtered=len(filtered)),
        page=params.page,
        page_size=params.page_size,
    )


@router.patch("/{vacancy_id}", response_model=VacancyOut)
def update_vacancy(vacancy_id: int, body: VacancyUpdate, db: DB) -> Vacancy:
    v = db.get(Vacancy, vacancy_id)
    if not v:
        raise HTTPException(404, "Vacancy not found")
    for k, val in body.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(v, k, val)
    db.commit()
    return v
