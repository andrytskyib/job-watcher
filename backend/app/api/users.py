"""Accounts and invite links, for admins (ADR 0010 §5, §7)."""

import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.invites import drop_links
from app.auth import AdminUser, digest, drop_sessions, require_admin, session_alive
from app.db import DB
from app.models import Invite, InviteKind, Role, User, utcnow
from app.schemas import InviteIn, InviteOut, LinkOut, UserOut, UserPatch, UsersOut

LINK_TTL = timedelta(days=7)

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


def _is_admin(u: User) -> bool:
    return u.role is Role.admin and u.is_active


def _lock(db: DB, request: Request, me: User, target: int | None = None) -> dict[int, User]:
    """The active admins and the target, locked until the commit: changes to accounts and links
    run one after another. So two admins can't demote each other at once, and one who was demoted
    or signed out everywhere while the request waited can't leave a link behind."""
    rows = db.scalars(
        select(User)
        .where(or_(and_(User.role == Role.admin, User.is_active), User.id == target))
        .order_by(User.id)  # one query, one order: no deadlock
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    users = {u.id: u for u in rows}
    if me.id not in users or not _is_admin(users[me.id]):
        db.rollback()
        raise HTTPException(403, "admin_required")
    if not session_alive(db, request):
        db.rollback()
        raise HTTPException(401, "Not signed in")
    if target is not None and target not in users:
        db.rollback()
        raise HTTPException(404, "User not found")
    return users


def _pending(db: DB, invite_id: int) -> Invite:
    inv = db.scalar(
        select(Invite).where(
            Invite.id == invite_id, Invite.kind == InviteKind.invite, Invite.used_at.is_(None)
        )
    )
    if inv is None:
        raise HTTPException(404, "Invite not found")
    return inv


def _drop_outstanding(db: DB, email: str) -> None:
    db.execute(delete(Invite).where(Invite.email == email, Invite.used_at.is_(None)))


def _issue(db: DB, me: User, link: Invite) -> LinkOut:
    """The token is in this one answer, stored nowhere."""
    token = secrets.token_urlsafe(32)
    link.token_hash, link.created_by = digest(token), me.id
    link.expires_at = utcnow() + LINK_TTL
    db.add(link)
    try:
        db.commit()
    except IntegrityError:  # one outstanding link per email (partial unique index)
        db.rollback()
        raise HTTPException(409, "link_conflict") from None
    return LinkOut(email=link.email, kind=link.kind, token=token, expires_at=link.expires_at)


def _invite(db: DB, me: User, email: str, role: Role) -> LinkOut:
    # First: it waits for an accept in progress, whose new account the next query then sees.
    _drop_outstanding(db, email)
    if account := db.scalar(select(User).where(User.email == email)):
        db.rollback()
        raise HTTPException(409, "account_exists" if account.is_active else "account_deactivated")
    return _issue(db, me, Invite(kind=InviteKind.invite, email=email, role=role))


@router.get("/users", response_model=UsersOut)
def list_users(db: DB) -> UsersOut:
    now = utcnow()
    pending = select(Invite).where(Invite.kind == InviteKind.invite, Invite.used_at.is_(None))
    return UsersOut(
        users=[UserOut.model_validate(u) for u in db.scalars(select(User).order_by(User.email))],
        invites=[
            InviteOut(
                id=i.id,
                email=i.email,
                role=i.role or Role.user,
                expires_at=i.expires_at,
                expired=i.expires_at <= now,
            )
            for i in db.scalars(pending.order_by(Invite.email))
        ],
    )


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, body: UserPatch, request: Request, me: AdminUser, db: DB) -> User:
    users = _lock(db, request, me, user_id)
    user, was_admin = users[user_id], _is_admin(users[user_id])
    only_admin = [u.id for u in users.values() if _is_admin(u)] == [user_id]
    if body.role is not None:
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
    lost_admin = was_admin and not _is_admin(user)
    if lost_admin and only_admin:
        db.rollback()
        raise HTTPException(409, "last_admin")
    if lost_admin or not user.is_active:
        drop_links(db, user)
    if not user.is_active:
        drop_sessions(db, user.id)
    db.commit()
    return user


@router.post("/users/{user_id}/reset", response_model=LinkOut)
def reset_password(user_id: int, request: Request, me: AdminUser, db: DB) -> LinkOut:
    user = _lock(db, request, me, user_id)[user_id]
    if user_id == me.id:  # that is /api/auth/password, which asks for the current one
        db.rollback()
        raise HTTPException(409, "own_account")
    if not user.is_active:
        db.rollback()
        raise HTTPException(409, "account_deactivated")
    drop_sessions(db, user.id)
    drop_links(db, user)
    return _issue(db, me, Invite(kind=InviteKind.reset, email=user.email, user_id=user.id))


@router.post("/invites", response_model=LinkOut, status_code=201)
def create_invite(body: InviteIn, request: Request, me: AdminUser, db: DB) -> LinkOut:
    _lock(db, request, me)
    return _invite(db, me, body.email, body.role)


@router.post("/invites/{invite_id}/renew", response_model=LinkOut)
def renew_invite(invite_id: int, request: Request, me: AdminUser, db: DB) -> LinkOut:
    _lock(db, request, me)
    old = _pending(db, invite_id)
    return _invite(db, me, old.email, old.role or Role.user)


@router.delete("/invites/{invite_id}", status_code=204)
def revoke_invite(invite_id: int, request: Request, me: AdminUser, db: DB) -> None:
    _lock(db, request, me)
    revoked = db.scalar(  # one statement: an invite accepted meanwhile is not "revoked"
        delete(Invite)
        .where(Invite.id == invite_id, Invite.kind == InviteKind.invite, Invite.used_at.is_(None))
        .returning(Invite.id)
    )
    if revoked is None:
        raise HTTPException(404, "Invite not found")
    db.commit()
