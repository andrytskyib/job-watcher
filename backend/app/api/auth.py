"""Sign-in, sign-out, the signed-in user and password change (ADR 0010 §2-§7)."""

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import select

from app.api.invites import drop_links
from app.auth import (
    CurrentUser,
    drop_sessions,
    lock_verified,
    session_alive,
    sign_in,
    sign_out,
)
from app.db import DB
from app.models import User, utcnow
from app.schemas import LoginIn, MeOut, PasswordChange
from app.services import passwords
from app.services.rate_limit import (
    LOGIN_PER_EMAIL,
    LOGIN_PER_IP,
    PASSWORD_PER_USER,
    client_ip,
    limiter,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


# Sync `def`: hashing must run in the thread pool, never on the event loop.
@router.post("/login", status_code=204)
def login(body: LoginIn, request: Request, response: Response, db: DB) -> None:
    ip = client_ip(request)
    by_email = f"{ip} {body.email}"
    limiter.hit("login", (ip, LOGIN_PER_IP), (by_email, LOGIN_PER_EMAIL))
    user = db.scalar(select(User).where(User.email == body.email))
    db.commit()  # connection back to the pool: a wait for a hash slot must not hold it
    ok = passwords.verify(body.password, user.password_hash if user else None)
    if user is None or not ok:
        raise HTTPException(401, "Email or password is incorrect.")
    new_hash = (
        passwords.hash_password(body.password) if passwords.outdated(user.password_hash) else None
    )
    # Also when two sign-ins rehash at once: the second gets this 401 and can just try again.
    if not lock_verified(db, user):
        raise HTTPException(401, "Email or password is incorrect.")
    if not user.is_active:  # only after a correct password: reveals nothing to a stranger
        raise HTTPException(403, "account_deactivated")
    limiter.clear("login", by_email)
    if new_hash:
        user.password_hash = new_hash
    user.last_login_at = utcnow()
    sign_in(db, user, request, response)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: DB) -> None:
    sign_out(db, request, response)


@router.get("/me", response_model=MeOut)
def me(user: CurrentUser) -> User:
    return user


@router.post("/password", status_code=204)
def change_password(
    body: PasswordChange, request: Request, response: Response, user: CurrentUser, db: DB
) -> None:
    limiter.hit("password", (str(user.id), PASSWORD_PER_USER))
    db.commit()  # as in login: no connection held while hashing
    if not passwords.verify(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect.")  # never 401: not a sign-out
    new_hash = passwords.hash_password(body.new_password)
    if not lock_verified(db, user) or not session_alive(db, request):
        raise HTTPException(401, "Not signed in")  # changed or signed out meanwhile
    user.password_hash = new_hash
    drop_sessions(db, user.id)
    drop_links(db, user)
    sign_in(db, user, request, response)  # rotates this session
    limiter.clear("password", str(user.id))
