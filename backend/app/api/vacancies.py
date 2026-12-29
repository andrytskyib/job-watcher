"""GET /api/vacancies evaluates every candidate row against the working copy in the query
params, on the fly (ADR 0007): SQL narrows by the cheap view params, the engine decides."""

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.auth import CurrentUser
from app.config import settings
from app.db import DB
from app.filters.engine import TO_MONTH, evaluate
from app.filters.profile import Decision, FilterName, FilterProfile, Verdict
from app.models import FilterProfileRow, Status, User, UserVacancyState, Vacancy, utcnow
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

router = APIRouter(prefix="/api/vacancies", tags=["vacancies"])

_posted = func.coalesce(Vacancy.published_at, Vacancy.first_seen_at)
_status = func.coalesce(UserVacancyState.status, Status.new)  # with _with_state


def _with_state(user: User) -> Select[Vacancy, UserVacancyState]:
    """Every vacancy with this user's own status and notes; no row = new, no notes."""
    mine = and_(UserVacancyState.vacancy_id == Vacancy.id, UserVacancyState.user_id == user.id)
    return select(Vacancy, UserVacancyState).outerjoin(UserVacancyState, mine)


def _listed(now: datetime) -> ColumnElement[bool]:
    """With _with_state. A job past the date its source states is gone, unless this user gave it a
    status or notes: an application must not vanish from the board."""
    unexpired = or_(Vacancy.expires_at.is_(None), Vacancy.expires_at > now)
    return or_(unexpired, _status != Status.new, UserVacancyState.notes != "")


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


def _own(r: Vacancy, state: UserVacancyState | None) -> VacancyOut:
    out = VacancyOut.model_validate(r)
    if state is not None:
        out.status, out.notes = state.status, state.notes
        out.status_changed_at = state.status_changed_at
    return out


def _out(
    r: Vacancy, state: UserVacancyState | None, d: Decision, dupes: list[Vacancy]
) -> VacancyOut:
    out = _own(r, state)
    out.duplicates = [DuplicateRef.model_validate(x) for x in dupes if x.id != r.id]
    out.score = d.score if d.visible else None
    out.match_reasons = [  # "not miltech" would be a chip on every card: trace only
        x.reason
        for x in d.results
        if x.verdict is Verdict.MATCH and x.filter is not FilterName.miltech
    ]
    out.unverified = d.unverified
    out.mismatch_reasons = [x.reason for x in d.results if x.hard and x.verdict is Verdict.MISMATCH]
    out.salary_usd_min = _usd(r.salary_min, r.salary_currency)
    out.salary_usd_max = _usd(r.salary_max, r.salary_currency)
    return out


@router.get("", response_model=VacancyPage)
def list_vacancies(
    params: Annotated[VacancyQuery, Query()], user: CurrentUser, db: DB
) -> VacancyPage:
    now, profile = utcnow(), params.to_profile()
    conds: list[ColumnElement[bool]] = [_listed(now)]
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
        conds.append(_status.in_(params.status))
    if params.days:  # exact: the engine's age filter uses the same date
        conds.append(_posted >= now - timedelta(days=params.days))
    found = db.execute(_with_state(user).where(*conds)).all()
    rows = [v for v, _ in found]
    state: dict[int, UserVacancyState | None] = {v.id: s for v, s in found}
    hidden = {i for i, s in state.items() if s is not None and s.status == Status.hidden}
    d = decision_cache.decisions(str(db.get_bind().engine.url), profile, rows, now)

    # Filtered out ignores the default "all but hidden" exclusion; an explicit status applies.
    matches = [r for r in rows if d[r.id].visible and (params.status or r.id not in hidden)]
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
        twins = _with_state(user).where(Vacancy.dedupe_key.in_(keys), _listed(now))
        for x in db.scalars(twins):
            dupes[x.dedupe_key].append(x)
    return VacancyPage(
        items=[_out(r, state[r.id], d[r.id], dupes[r.dedupe_key]) for r in page],
        total=len(tab),
        counts=TabCounts(matches=len(matches), filtered=len(filtered)),
        page=params.page,
        page_size=params.page_size,
    )


@router.get("/summary", response_model=Summary)
def summary(user: CurrentUser, db: DB) -> Summary:
    count, now = func.count(), utcnow()
    listed = _with_state(user).where(_listed(now))
    sources = listed.with_only_columns(Vacancy.source, count).group_by(Vacancy.source)
    by_source = {k: n for k, n in db.execute(sources)}
    mine = listed.with_only_columns(_status, count).group_by(_status)
    by_status = {k: n for k, n in db.execute(mine)}
    fresh = db.scalar(listed.with_only_columns(count).where(_posted >= now - timedelta(hours=24)))
    return Summary(
        by_source=by_source,
        by_status={s: by_status.get(s, 0) for s in Status},
        new_24h=fresh or 0,
    )


def _profile(params: ProfileQuery, user: User, db: DB) -> tuple[FilterProfile, str | None]:
    """As the list (docs/UI_DESIGN.md, URL query params): any profile param, `profile` included,
    is the complete working copy, named after the base profile (null if unknown). Only a URL
    with none loads the active profile; no active profile = empty (hides only miltech)."""
    mine = select(FilterProfileRow).where(FilterProfileRow.user_id == user.id)
    if params.model_fields_set:
        base = db.scalar(mine.where(FilterProfileRow.id == params.profile))
        return params.to_profile(), base.name if base else None
    active = db.scalar(mine.where(FilterProfileRow.is_active))
    if active is None:
        return FilterProfile(), None
    return FilterProfile.model_validate(active.profile), active.name


@router.get("/{vacancy_id}", response_model=VacancyDetail)
def get_vacancy(
    vacancy_id: int, params: Annotated[ProfileQuery, Query()], user: CurrentUser, db: DB
) -> VacancyDetail:
    now = utcnow()  # one row: no cache, so evaluated_at is exact
    one = _with_state(user).where(Vacancy.id == vacancy_id, _listed(now))
    found = db.execute(one).one_or_none()
    if found is None:
        raise HTTPException(404, "Vacancy not found")
    v, state = found
    profile, name = _profile(params, user, db)
    d = evaluate(
        profile,
        decision_cache.row_dto(v),
        rates=settings.rates,
        now=now,
        first_seen_at=v.first_seen_at,
    )
    twins = _with_state(user).where(Vacancy.dedupe_key == v.dedupe_key, _listed(now))
    dupes = list(db.scalars(twins))
    decision = DecisionOut(**d.model_dump(), profile=name, evaluated_at=now)
    return VacancyDetail(**_out(v, state, d, dupes).model_dump(), decision=decision)


@router.patch("/{vacancy_id}", response_model=VacancyOut)
def update_vacancy(vacancy_id: int, body: VacancyUpdate, user: CurrentUser, db: DB) -> VacancyOut:
    v = db.get(Vacancy, vacancy_id)
    if not v:
        raise HTTPException(404, "Vacancy not found")
    key = {"user_id": user.id, "vacancy_id": v.id}
    if changes := body.model_dump(exclude_unset=True, exclude_none=True):
        new = insert(UserVacancyState).values(**key, status=Status.new, notes="")
        db.execute(new.on_conflict_do_nothing())  # two first PATCHes may arrive together
    state = db.get(UserVacancyState, key)
    if state is not None:
        if "status" in changes and changes["status"] != state.status:
            state.status_changed_at = utcnow()
        for k, val in changes.items():
            setattr(state, k, val)
        db.commit()
    return _own(v, state)
