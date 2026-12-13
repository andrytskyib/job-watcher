from collections import defaultdict
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import ColumnElement, and_, func, not_, or_, select

from app.db import DB
from app.models import Status, Vacancy, utcnow
from app.schemas import (
    DuplicateRef,
    VacancyFilters,
    VacancyOut,
    VacancyPage,
    VacancyQuery,
    VacancyUpdate,
)

router = APIRouter(prefix="/api/vacancies", tags=["vacancies"])

_posted = func.coalesce(Vacancy.published_at, Vacancy.first_seen_at)


def _text(kw: str) -> ColumnElement[bool]:
    return or_(
        Vacancy.title.icontains(kw, autoescape=True),
        Vacancy.description.icontains(kw, autoescape=True),
    )


def filter_conditions(f: VacancyFilters) -> list[ColumnElement[bool]]:
    c: list[ColumnElement[bool]] = []
    if f.q:
        c.append(_text(f.q))
    if f.include:
        c.append(or_(*(_text(k) for k in f.include)))
    # Exclude matches title only: excluding on description drops too much ("work with seniors").
    c += [not_(Vacancy.title.icontains(k, autoescape=True)) for k in f.exclude]
    if f.sources:
        c.append(Vacancy.source.in_(f.sources))
    if f.remote:
        # Same rows as the old is_remote filter: unknown (null) is dropped, which ADR 0001
        # flags. Reworked when view filters retire (docs/UI_DESIGN.md, retired params).
        c.append(Vacancy.work_format == "remote")
    elif f.remote is False:  # not known to be remote, so unknown (null) stays in
        c.append(or_(Vacancy.work_format.is_(None), Vacancy.work_format != "remote"))
    if f.location:
        c.append(Vacancy.location.icontains(f.location, autoescape=True))
    if f.salary_min is not None:
        # ponytail: ignores currency; add conversion if sources stop being mostly USD.
        c.append(func.coalesce(Vacancy.salary_max, Vacancy.salary_min) >= f.salary_min)
    if f.seniority:
        c.append(Vacancy.seniority.in_(f.seniority))
    if f.employment_type:
        c.append(Vacancy.employment_type.in_(f.employment_type))
    c.append(Vacancy.status.in_(f.status) if f.status else Vacancy.status != Status.hidden)
    if f.days:
        c.append(_posted >= utcnow() - timedelta(days=f.days))
    if f.exclude_companies:
        c.append(func.lower(Vacancy.company).not_in([x.lower() for x in f.exclude_companies]))
    if not f.show_duplicates:
        # One row per dedupe_key: the oldest matching vacancy represents the group.
        first = select(func.min(Vacancy.id)).where(and_(*c)).group_by(Vacancy.dedupe_key)
        c.append(Vacancy.id.in_(first))
    return c


_SORT: dict[str, ColumnElement[Any]] = {
    "date": _posted.asc(),
    "-date": _posted.desc(),
    "salary": func.coalesce(Vacancy.salary_max, Vacancy.salary_min).asc().nulls_last(),
    "-salary": func.coalesce(Vacancy.salary_max, Vacancy.salary_min).desc().nulls_last(),
}


@router.get("", response_model=VacancyPage)
def list_vacancies(params: Annotated[VacancyQuery, Query()], db: DB) -> VacancyPage:
    conds = filter_conditions(params)
    total = db.scalar(select(func.count()).select_from(Vacancy).where(*conds)) or 0
    rows = db.scalars(
        select(Vacancy)
        .where(*conds)
        .order_by(_SORT[params.sort], Vacancy.id.desc())
        .offset((params.page - 1) * params.page_size)
        .limit(params.page_size)
    ).all()

    dupes: dict[str, list[Vacancy]] = defaultdict(list)
    keys = {r.dedupe_key for r in rows}
    if keys:
        for d in db.scalars(select(Vacancy).where(Vacancy.dedupe_key.in_(keys))):
            dupes[d.dedupe_key].append(d)

    items = []
    for r in rows:
        out = VacancyOut.model_validate(r)
        out.duplicates = [
            DuplicateRef.model_validate(d) for d in dupes[r.dedupe_key] if d.id != r.id
        ]
        items.append(out)
    return VacancyPage(items=items, total=total, page=params.page, page_size=params.page_size)


@router.patch("/{vacancy_id}", response_model=VacancyOut)
def update_vacancy(vacancy_id: int, body: VacancyUpdate, db: DB) -> Vacancy:
    v = db.get(Vacancy, vacancy_id)
    if not v:
        raise HTTPException(404, "Vacancy not found")
    for k, val in body.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(v, k, val)
    db.commit()
    return v
