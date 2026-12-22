"""Invite and reset links, the public side (ADR 0010 §7). The token comes in the body only, and
every dead one (unknown, expired, used, revoked, account gone or deactivated) looks the same."""

from typing import NoReturn

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.auth import digest, drop_sessions, sign_in
from app.db import DB
from app.models import Invite, InviteKind, Role, User, utcnow
from app.schemas import AcceptIn, InviteInfo, TokenIn
from app.services.passwords import hash_password
from app.services.rate_limit import TOKEN_PER_IP, client_ip, limiter

router = APIRouter(prefix="/api/invites", tags=["invites"])


def drop_links(db: DB, user: User) -> None:
    """The outstanding links for this account and the ones it created: whoever had the account
    may have planted them as a way back in (the caller commits)."""
    theirs = or_(Invite.email == user.email, Invite.created_by == user.id)
    db.execute(delete(Invite).where(theirs, Invite.used_at.is_(None)))


def _dead(db: DB) -> NoReturn:
    db.rollback()
    raise HTTPException(404, "This link does not work")


def _live(db: DB, token: str) -> Invite:
    inv = db.scalar(
        select(Invite).where(
            Invite.token_hash == digest(token),
            Invite.used_at.is_(None),
            Invite.expires_at > utcnow(),
        )
    )
    if inv is None:
        _dead(db)
    user = db.scalar(select(User).where(User.email == inv.email))
    usable = user is None if inv.kind is InviteKind.invite else user is not None and user.is_active
    if not usable:
        _dead(db)
    return inv


@router.post("/lookup", response_model=InviteInfo)
def lookup(body: TokenIn, request: Request, db: DB) -> Invite:
    limiter.hit("token", (client_ip(request), TOKEN_PER_IP))
    return _live(db, body.token)


@router.post("/accept", status_code=204)
def accept(body: AcceptIn, request: Request, response: Response, db: DB) -> None:
    limiter.hit("token", (client_ip(request), TOKEN_PER_IP))
    inv = _live(db, body.token)
    invite_id, user_id, email, role = inv.id, inv.user_id, inv.email, inv.role or Role.user
    db.commit()  # connection back to the pool while hashing, as in login
    password_hash = hash_password(body.password)

    # From here on the link may be gone. Locks: the user's row, then the invite's (as api/users.py).
    user = None
    if user_id is not None:
        user = db.scalar(
            select(User)
            .where(User.id == user_id, User.is_active)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if user is None:
            _dead(db)
    now = utcnow()
    used = db.scalar(  # one statement: of two accepts at once, one gets no row back
        update(Invite)
        .where(Invite.id == invite_id, Invite.used_at.is_(None), Invite.expires_at > now)
        .values(used_at=now)
        .returning(Invite.id)
    )
    if used is None:
        _dead(db)
    if user is None:
        user = User(email=email, role=role, password_hash=password_hash)
        db.add(user)
        try:
            db.flush()
        except IntegrityError:  # got an account since, e.g. from create-admin
            _dead(db)
    else:
        user.password_hash = password_hash
        drop_sessions(db, user.id)
    drop_links(db, user)
    user.last_login_at = now
    sign_in(db, user, request, response)
