import logging
from datetime import timedelta

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select, update

from app.auth import CurrentUser
from app.db import DB
from app.filters.profile import FilterProfile
from app.models import FilterDecision, FilterProfileRow, User, Vacancy, utcnow
from app.schemas import (
    ProfileIn,
    ProfileOut,
    ProfilePatch,
    ProfileStats,
    TelegramChat,
    TelegramStatus,
)
from app.services import notifier

router = APIRouter(prefix="/api/profiles", tags=["profiles"])
log = logging.getLogger(__name__)

# Each profile may cost one Telegram message per run, sent one by one inside the run.
MAX_PROFILES = 20


def _get(db: DB, user: User, profile_id: int) -> FilterProfileRow:
    p = db.get(FilterProfileRow, profile_id)
    if not p or p.user_id != user.id:  # another user's: same answer as none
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
        except ValidationError as exc:  # not its text: that quotes the user's private rules
            why = [(e["loc"], e["type"]) for e in exc.errors()]
            log.error("filter profile #%s is invalid, not listed: %s", r.id, why)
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


def _telegram(user: User) -> TelegramStatus:
    return TelegramStatus(
        configured=notifier.configured(),
        bot_username=notifier.bot_username(),
        chat_id=user.telegram_chat_id,
    )


@router.get("/telegram", response_model=TelegramStatus)
def telegram_status(user: CurrentUser, db: DB) -> TelegramStatus:
    db.commit()  # gives the connection back while Telegram may be asked for the bot's name
    return _telegram(user)


@router.put("/telegram", response_model=TelegramStatus)
def set_telegram_chat(body: TelegramChat, user: CurrentUser, db: DB) -> TelegramStatus:
    """No test message and no proof that the chat is yours: an accepted risk (ADR 0010 §9)."""
    user.telegram_chat_id = body.chat_id
    db.commit()
    return _telegram(user)


@router.get("", response_model=list[ProfileOut])
def list_profiles(user: CurrentUser, db: DB) -> list[ProfileOut]:
    mine = select(FilterProfileRow).where(FilterProfileRow.user_id == user.id)
    return _out(list(db.scalars(mine.order_by(FilterProfileRow.name))), db)


@router.post("", response_model=ProfileOut, status_code=201)
def create_profile(body: ProfileIn, user: CurrentUser, db: DB) -> ProfileOut:
    db.execute(select(User.id).where(User.id == user.id).with_for_update())  # one at a time
    mine = select(func.count()).where(FilterProfileRow.user_id == user.id)
    if (db.scalar(mine) or 0) >= MAX_PROFILES:
        raise HTTPException(409, f"At most {MAX_PROFILES} profiles: delete one first")
    p = FilterProfileRow(**body.model_dump(mode="json"), user_id=user.id, is_active=False)
    _sync(p)
    db.add(p)
    db.commit()
    return _out([p], db)[0]


@router.patch("/{profile_id}", response_model=ProfileOut)
def update_profile(profile_id: int, body: ProfilePatch, user: CurrentUser, db: DB) -> ProfileOut:
    if body.is_active:
        # The user's row is the lock: two activations at once run one after the other, and the
        # second reads the profile as the first left it.
        db.execute(select(User.id).where(User.id == user.id).with_for_update())
    p = _get(db, user, profile_id)
    if body.is_active:  # one active per user (unique index): clear the others before setting it
        others = (FilterProfileRow.user_id == user.id) & (FilterProfileRow.id != p.id)
        db.execute(update(FilterProfileRow).where(others).values(is_active=False))
    for k, v in body.model_dump(mode="json", exclude_none=True).items():
        setattr(p, k, v)
    _sync(p)
    try:  # a stored profile that no longer validates is fixed by sending a full one
        FilterProfile.model_validate(p.profile)
    except ValidationError:
        db.rollback()
        raise HTTPException(422, "Stored profile is invalid: send a full `profile`") from None
    db.commit()
    return _out([p], db)[0]


@router.delete("/{profile_id}", status_code=204)
def delete_profile(profile_id: int, user: CurrentUser, db: DB) -> None:
    db.delete(_get(db, user, profile_id))
    db.commit()
