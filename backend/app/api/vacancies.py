"""GET /api/vacancies evaluates every candidate row against the working copy in the query
params, on the fly (ADR 0007): SQL narrows by the cheap view params, the engine decides."""

from collections import defaultdict
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import ColumnElement, func, or_, select

from app.auth import current_user
from app.config import settings
from app.db import DB
from app.filters.engine import TO_MONTH, evaluate
from app.filters.profile import Decision, FilterProfile, Verdict
from app.models import FilterProfileRow, Status, Vacancy, utcnow
from app.schemas import (
    DecisionOut,
    DuplicateRef,
    ProfileQuery,
    Summary,
    TabCounts,
    VacancyDetail,
    VacancyOut,
    VacancyPage,
    VacancyQuery,
    VacancyUpdate,
)
from app.services import decision_cache

router = APIRouter(
    prefix="/api/vacancies", tags=["vacancies"], dependencies=[Depends(current_user)]
)

_posted = func.coalesce(Vacancy.published_at, Vacancy.first_seen_at)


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


def _usd(x: int | None, cur: str | None) -> int | None:
    """For display next to a non-USD salary (the card's "≈ $X USD"); same rates as the engine."""
    rate = settings.rates.get(cur or "")
    return None if x is None or rate is None or cur == "USD" else round(x * rate)


def _out(r: Vacancy, d: Decision, dupes: list[Vacancy]) -> VacancyOut:
    out = VacancyOut.model_validate(r)
    out.duplicates = [DuplicateRef.model_validate(x) for x in dupes if x.id != r.id]
    out.score = d.score if d.visible else None
    out.match_reasons = [x.reason for x in d.results if x.verdict is Verdict.MATCH]
    out.unverified = d.unverified
    out.mismatch_reasons = [x.reason for x in d.results if x.hard and x.verdict is Verdict.MISMATCH]
    out.salary_usd_min = _usd(r.salary_min, r.salary_currency)
    out.salary_usd_max = _usd(r.salary_max, r.salary_currency)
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
    d = decision_cache.decisions(str(db.get_bind().engine.url), profile, rows, now)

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


@router.get("/summary", response_model=Summary)
def summary(db: DB) -> Summary:
    count = func.count()
    by_source = {
        k: n for k, n in db.execute(select(Vacancy.source, count).group_by(Vacancy.source))
    }
    by_status = {
        k: n for k, n in db.execute(select(Vacancy.status, count).group_by(Vacancy.status))
    }
    fresh = db.scalar(select(count).where(_posted >= utcnow() - timedelta(hours=24)))
    return Summary(
        by_source=by_source,
        by_status={s: by_status.get(s, 0) for s in Status},
        new_24h=fresh or 0,
    )


def _profile(params: ProfileQuery, db: DB) -> tuple[FilterProfile, str | None]:
    """As the list (docs/UI_DESIGN.md, URL query params): any profile param, `profile` included,
    is the complete working copy, named after the base profile (null if unknown). Only a URL
    with none loads the active profile; no active profile = empty (everything visible)."""
    if params.model_fields_set:
        base = db.get(FilterProfileRow, params.profile) if params.profile is not None else None
        return params.to_profile(), base.name if base else None
    active = db.scalar(select(FilterProfileRow).where(FilterProfileRow.is_active))
    if active is None:
        return FilterProfile(), None
    return FilterProfile.model_validate(active.profile), active.name


@router.get("/{vacancy_id}", response_model=VacancyDetail)
def get_vacancy(vacancy_id: int, params: Annotated[ProfileQuery, Query()], db: DB) -> VacancyDetail:
    v = db.get(Vacancy, vacancy_id)
    if not v:
        raise HTTPException(404, "Vacancy not found")
    profile, name = _profile(params, db)
    now = utcnow()  # one row: no cache, so evaluated_at is exact
    d = evaluate(
        profile,
        decision_cache.row_dto(v),
        rates=settings.rates,
        now=now,
        first_seen_at=v.first_seen_at,
    )
    dupes = list(db.scalars(select(Vacancy).where(Vacancy.dedupe_key == v.dedupe_key)))
    decision = DecisionOut(**d.model_dump(), profile=name, evaluated_at=now)
    return VacancyDetail(**_out(v, d, dupes).model_dump(), decision=decision)


@router.patch("/{vacancy_id}", response_model=VacancyOut)
def update_vacancy(vacancy_id: int, body: VacancyUpdate, db: DB) -> Vacancy:
    v = db.get(Vacancy, vacancy_id)
    if not v:
        raise HTTPException(404, "Vacancy not found")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if "status" in changes and changes["status"] != v.status:
        v.status_changed_at = utcnow()
    for k, val in changes.items():
        setattr(v, k, val)
    db.commit()
    return v
