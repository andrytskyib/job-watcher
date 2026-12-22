import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select, update

from app.auth import current_user
from app.db import DB
from app.filters.profile import FilterProfile
from app.models import FilterDecision, FilterProfileRow, Vacancy, utcnow
from app.schemas import ProfileIn, ProfileOut, ProfilePatch, ProfileStats, TelegramStatus
from app.services import notifier

router = APIRouter(prefix="/api/profiles", tags=["profiles"], dependencies=[Depends(current_user)])
log = logging.getLogger(__name__)


def _get(db: DB, profile_id: int) -> FilterProfileRow:
    p = db.get(FilterProfileRow, profile_id)
    if not p:
        raise HTTPException(404, "Profile not found")
    return p


def _stats(db: DB, ids: list[int]) -> dict[int, ProfileStats]:
    """Counts the stored decisions; a profile the pipeline never evaluated has none."""
    fresh = Vacancy.first_seen_at >= utcnow() - timedelta(hours=24)
    rows = db.execute(
        select(
            FilterDecision.profile_id,
            func.count().filter(FilterDecision.visible),
            func.count().filter(~FilterDecision.visible),
            func.count().filter(FilterDecision.visible & fresh),
        )
        .join(Vacancy, Vacancy.id == FilterDecision.vacancy_id)
        .where(FilterDecision.profile_id.in_(ids))
        .group_by(FilterDecision.profile_id)
    )
    return {pid: ProfileStats(matches=m, filtered_out=f, new_24h=n) for pid, m, f, n in rows}


def _out(rows: list[FilterProfileRow], db: DB) -> list[ProfileOut]:
    """A stored profile that no longer validates is logged and left out, the way the pipeline
    skips it: one bad row never makes the whole list fail."""
    stats, out = _stats(db, [r.id for r in rows]), []
    for r in rows:
        try:
            profile = FilterProfile.model_validate(r.profile)
        except ValidationError:
            log.error("filter profile %r (#%s) is invalid, not listed", r.name, r.id, exc_info=True)
            continue
        out.append(
            ProfileOut(
                id=r.id,
                name=r.name,
                profile=profile,
                notify=r.notify,
                is_active=r.is_active,
                stats=stats.get(r.id, ProfileStats()),
            )
        )
    return out


def _sync(p: FilterProfileRow) -> None:
    """The row's name/notify are the truth; FilterProfile carries copies of both."""
    p.profile = {**p.profile, "name": p.name, "notify": p.notify}


@router.get("/telegram", response_model=TelegramStatus)
def telegram_status() -> TelegramStatus:
    """The bot config itself stays server-side; the UI only learns whether it is set."""
    return TelegramStatus(configured=notifier.configured())


@router.get("", response_model=list[ProfileOut])
def list_profiles(db: DB) -> list[ProfileOut]:
    rows = db.scalars(select(FilterProfileRow).order_by(FilterProfileRow.name)).all()
    return _out(list(rows), db)


@router.post("", response_model=ProfileOut, status_code=201)
def create_profile(body: ProfileIn, db: DB) -> ProfileOut:
    p = FilterProfileRow(**body.model_dump(mode="json"), is_active=False)
    _sync(p)
    db.add(p)
    db.commit()
    return _out([p], db)[0]


@router.patch("/{profile_id}", response_model=ProfileOut)
def update_profile(profile_id: int, body: ProfilePatch, db: DB) -> ProfileOut:
    p = _get(db, profile_id)
    for k, v in body.model_dump(mode="json", exclude_none=True).items():
        setattr(p, k, v)
    if body.is_active:  # at most one active profile
        db.execute(
            update(FilterProfileRow).where(FilterProfileRow.id != p.id).values(is_active=False)
        )
    _sync(p)
    try:  # a stored profile that no longer validates is fixed by sending a full one
        FilterProfile.model_validate(p.profile)
    except ValidationError:
        db.rollback()
        raise HTTPException(422, "Stored profile is invalid: send a full `profile`") from None
    db.commit()
    return _out([p], db)[0]


@router.delete("/{profile_id}", status_code=204)
def delete_profile(profile_id: int, db: DB) -> None:
    db.delete(_get(db, profile_id))
    db.commit()
