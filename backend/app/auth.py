"""Cookie sessions and the access dependencies (ADR 0010 §3, §5)."""

import hashlib
import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import delete, or_, select, update

from app.config import settings
from app.db import DB
from app.models import Role, User, UserSession, utcnow

IDLE = timedelta(days=7)
ABSOLUTE = timedelta(days=30)
TOUCH_EVERY = timedelta(hours=1)  # last_seen_at: no write per request


def cookie_name() -> str:
    # __Host-: browsers require Secure, Path=/ and no Domain, so no sibling host can plant one.
    return "__Host-jw_session" if settings.app_env == "prod" else "jw_session"


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(db: DB, user: User, user_agent: str | None = None) -> str:
    """Adds a session row (the caller commits); returns the cookie token, stored nowhere."""
    now, token = utcnow(), secrets.token_urlsafe(32)
    db.add(
        UserSession(
            id=digest(token),
            user_id=user.id,
            created_at=now,
            expires_at=now + ABSOLUTE,
            last_seen_at=now,
            user_agent=user_agent[:300] if user_agent else None,
        )
    )
    return token


def sign_in(db: DB, user: User, request: Request, response: Response) -> None:
    """Always a fresh session: the one the request came with is dropped, never reused."""
    now = utcnow()
    if old := request.cookies.get(cookie_name()):
        db.execute(delete(UserSession).where(UserSession.id == digest(old)))
    # Opportunistic purge of everyone's expired rows; skips locked ones, so two sign-ins that hold
    # their own rows never wait for each other (deadlock).
    expired = or_(UserSession.expires_at <= now, UserSession.last_seen_at <= now - IDLE)
    free = select(UserSession.id).where(expired).with_for_update(skip_locked=True)
    db.execute(delete(UserSession).where(UserSession.id.in_(free)))
    token = new_session(db, user, request.headers.get("user-agent"))
    db.commit()
    response.set_cookie(
        cookie_name(),
        token,
        max_age=int(ABSOLUTE.total_seconds()),
        path="/",
        secure=settings.app_env == "prod",
        httponly=True,
        samesite="lax",
    )


def sign_out(db: DB, request: Request, response: Response) -> None:
    if token := request.cookies.get(cookie_name()):
        db.execute(delete(UserSession).where(UserSession.id == digest(token)))
        db.commit()
    response.delete_cookie(
        cookie_name(),
        path="/",
        secure=settings.app_env == "prod",
        httponly=True,
        samesite="lax",
    )


def lock_verified(db: DB, user: User) -> bool:
    """Hashing takes long and holds no transaction, so a password change may commit meanwhile.
    Reloads and locks the row until the commit; False if the hash just verified is gone."""
    verified = user.password_hash
    fresh = db.scalar(
        select(User)
        .where(User.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return fresh is not None and fresh.password_hash == verified


def session_alive(db: DB, request: Request) -> bool:
    token = request.cookies.get(cookie_name(), "")
    row = db.scalar(select(UserSession.id).where(UserSession.id == digest(token)))
    return row is not None


def drop_sessions(db: DB, user_id: int) -> None:
    db.execute(delete(UserSession).where(UserSession.user_id == user_id))


def current_user(request: Request, db: DB) -> User:
    """Role and is_active come from the DB on every request, so changes apply at once."""
    token = request.cookies.get(cookie_name())
    row = (
        token
        and db.execute(
            select(UserSession, User)
            .join(User, User.id == UserSession.user_id)
            .where(UserSession.id == digest(token))
        ).one_or_none()
    )
    if not row:
        raise HTTPException(401, "Not signed in")
    session, user = row
    now = utcnow()
    if session.expires_at <= now or session.last_seen_at <= now - IDLE or not user.is_active:
        db.execute(delete(UserSession).where(UserSession.id == session.id))
        db.commit()
        raise HTTPException(401, "Not signed in")
    if session.last_seen_at <= now - TOUCH_EVERY:
        # Core, not the ORM: a sign-out may have deleted the row meanwhile.
        db.execute(update(UserSession).where(UserSession.id == session.id).values(last_seen_at=now))
        db.commit()
    return user


def first_admin(db: DB) -> User | None:
    """The lowest-id admin: the default user of the CLI, and who the pre-#24 data went to."""
    return db.scalar(select(User).where(User.role == Role.admin).order_by(User.id).limit(1))


CurrentUser = Annotated[User, Depends(current_user)]


def require_admin(user: CurrentUser) -> User:
    if user.role is not Role.admin:
        raise HTTPException(403, "admin_required")
    return user


AdminUser = Annotated[User, Depends(require_admin)]
