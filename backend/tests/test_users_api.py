"""Invites, resets and account management (ADR 0010 §5, §7)."""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app import models
from app.api import invites, users
from app.auth import digest, drop_sessions
from app.middleware import redact_invites
from app.models import Invite, Role, User, UserSession
from app.services import passwords
from app.services.rate_limit import TOKEN_PER_IP
from tests.test_auth_api import _api_routes

PW = "a long enough phrase"

SignIn = Callable[[User], TestClient]
MakeUser = Callable[..., User]


@pytest.fixture
def ann(make_user: MakeUser) -> User:
    return make_user("ann@x.io", Role.user, password_hash=passwords.hash_password(PW))


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    now = [datetime(2026, 12, 1, 12)]
    monkeypatch.setattr(models, "fake_now", lambda: now[0])
    return now


def invite(c: TestClient, email: str = "bob@x.io", role: str = "user"):
    return c.post("/api/admin/invites", json={"email": email, "role": role})


def token(c: TestClient, email: str = "bob@x.io", role: str = "user") -> str:
    r = invite(c, email, role)
    assert r.status_code == 201, r.text
    return r.json()["token"]


def reset(c: TestClient, user: User) -> str:
    r = c.post(f"/api/admin/users/{user.id}/reset")
    assert r.status_code == 200, r.text
    return r.json()["token"]


def lookup(c: TestClient, t: str):
    return c.post("/api/invites/lookup", json={"token": t})


def accept(c: TestClient, t: str, password: str = PW):
    return c.post("/api/invites/accept", json={"token": t, "password": password})


def patch(c: TestClient, user: User, **body: object):
    return c.patch(f"/api/admin/users/{user.id}", json=body)


def dead(c: TestClient, t: str) -> bool:
    answers = [lookup(c, t), accept(c, t)]
    assert {(r.status_code, r.text) for r in answers} == {
        (404, '{"detail":"This link does not work"}')
    }
    return True


def test_a_user_gets_403_on_every_admin_route(ann: User, sign_in: SignIn) -> None:
    c = sign_in(ann)
    routes = [(m, r) for m, r in _api_routes() if r.path.startswith("/api/admin")]
    assert len(routes) == 6
    for method, r in routes:
        res = c.request(method, r.path.format(**dict.fromkeys(r.param_convertors, "1")))
        assert (res.status_code, res.json()["detail"]) == (403, "admin_required"), r.path


def test_invite_to_account(
    client: TestClient, anon: TestClient, db: Session, clock: list[datetime]
) -> None:
    r = invite(client, " Bob@X.io ")
    body = r.json()
    t = body.pop("token")
    assert body == {"email": "bob@x.io", "kind": "invite", "expires_at": "2026-12-08T12:00:00"}
    assert len(t) >= 43
    assert db.scalar(select(Invite.token_hash)) == digest(t)  # the token itself is not stored
    listed = client.get("/api/admin/users").json()
    assert [(i["email"], i["role"], i["expired"]) for i in listed["invites"]] == [
        ("bob@x.io", "user", False)
    ]
    assert t not in str(listed) and digest(t) not in str(listed)

    assert lookup(anon, t).json() == {"email": "bob@x.io", "kind": "invite", "role": "user"}
    assert accept(anon, t, "too short").status_code == 422  # burns nothing
    assert accept(anon, t).status_code == 204
    me = anon.get("/api/auth/me").json()
    assert (me["email"], me["role"]) == ("bob@x.io", "user")
    listed = client.get("/api/admin/users").json()
    assert listed["invites"] == []
    bob = next(u for u in listed["users"] if u["email"] == "bob@x.io")
    assert bob["is_active"] and bob["last_login_at"] == "2026-12-01T12:00:00"
    assert dead(anon, t)
    login = {"email": "bob@x.io", "password": PW}
    assert anon.post("/api/auth/login", json=login).status_code == 204


def test_dead_links_look_the_same(
    client: TestClient, anon: TestClient, make_user: MakeUser, clock: list[datetime]
) -> None:
    assert dead(anon, "unknown")
    old = token(client)
    new = token(client)  # inviting again replaces the link
    assert dead(anon, old) and lookup(anon, new).status_code == 200
    clock[0] += timedelta(days=7)
    assert dead(anon, new)
    [listed] = client.get("/api/admin/users").json()["invites"]
    assert listed["expired"]
    renewed = client.post(f"/api/admin/invites/{listed['id']}/renew").json()["token"]
    assert lookup(anon, renewed).status_code == 200
    [listed] = client.get("/api/admin/users").json()["invites"]
    assert client.delete(f"/api/admin/invites/{listed['id']}").status_code == 204
    assert dead(anon, renewed)
    for call in (
        client.delete(f"/api/admin/invites/{listed['id']}"),
        client.post(f"/api/admin/invites/{listed['id']}/renew"),
    ):
        assert call.status_code == 404
    last = token(client)
    make_user("bob@x.io", Role.user)  # e.g. create-admin, after the invite was sent
    assert dead(anon, last)


def test_an_account_created_during_accept_is_a_dead_link(
    client: TestClient, anon: TestClient, make_user: MakeUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    t, hash_password = token(client), passwords.hash_password

    def slow(password: str) -> str:
        make_user("bob@x.io", Role.user)
        return hash_password(password)

    monkeypatch.setattr(invites, "hash_password", slow)
    assert accept(anon, t).status_code == 404


def test_only_one_of_two_accepts_wins(
    client: TestClient, anon: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    t, hash_password = token(client), passwords.hash_password

    def slow(password: str) -> str:
        monkeypatch.setattr(invites, "hash_password", hash_password)
        assert accept(anon, t, "the other one's phrase").status_code == 204
        return hash_password(password)

    monkeypatch.setattr(invites, "hash_password", slow)
    assert accept(anon, t).status_code == 404
    stored = db.scalar(select(User.password_hash).where(User.email == "bob@x.io"))
    assert passwords.verify("the other one's phrase", stored)


def test_existing_accounts_cannot_be_invited(client: TestClient, ann: User) -> None:
    r = invite(client, "ann@x.io")
    assert (r.status_code, r.json()["detail"]) == (409, "account_exists")
    patch(client, ann, is_active=False)
    r = invite(client, "ann@x.io")
    assert (r.status_code, r.json()["detail"]) == (409, "account_deactivated")
    assert invite(client, "not an email").status_code == 422


def test_a_lost_race_for_the_outstanding_link_is_409(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    token(client)
    monkeypatch.setattr(users, "_drop_outstanding", lambda *_: None)  # the other came after it
    r = invite(client)
    assert (r.status_code, r.json()["detail"]) == (409, "link_conflict")


def test_inviting_waits_for_an_accept_in_progress(
    client: TestClient, make_user: MakeUser, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    token(client)
    drop = users._drop_outstanding

    def accepted_meanwhile(s: Session, email: str) -> None:
        make_user(email, Role.user)
        drop(s, email)

    monkeypatch.setattr(users, "_drop_outstanding", accepted_meanwhile)
    r = invite(client)
    assert (r.status_code, r.json()["detail"]) == (409, "account_exists")


def test_account_changes_lock_the_users_they_check(
    client: TestClient, anon: TestClient, ann: User, db: Session
) -> None:
    """Without the locks two admins could demote each other at once and leave none."""
    seen: list[str] = []
    event.listen(
        db,
        "do_orm_execute",
        lambda s: seen.append(str(s.statement.compile(dialect=postgresql.dialect()))),
    )

    def locks() -> list[str]:
        found = [q for q in seen if "FROM users" in q and q.endswith("FOR UPDATE")]
        seen.clear()
        return found

    assert patch(client, ann, role="admin").status_code == 200
    [q] = locks()  # the admins and the target together, in one order
    assert "OR users.id =" in q and "ORDER BY users.id" in q
    t = reset(client, ann)
    assert len(locks()) == 1
    assert accept(anon, t).status_code == 204
    assert len(locks()) == 1


def test_reset(client: TestClient, anon: TestClient, ann: User, sign_in: SignIn) -> None:
    hers = sign_in(ann)
    t = reset(client, ann)
    assert hers.get("/api/auth/me").status_code == 401  # signed out at once
    assert lookup(anon, t).json() == {"email": "ann@x.io", "kind": "reset", "role": None}
    assert client.get("/api/admin/users").json()["invites"] == []  # not an invite
    again = sign_in(ann)
    assert accept(anon, t, "a brand new phrase").status_code == 204
    assert anon.get("/api/auth/me").json()["email"] == "ann@x.io"
    assert again.get("/api/auth/me").status_code == 401
    assert dead(anon, t)
    assert passwords.verify("a brand new phrase", ann.password_hash)
    assert client.post("/api/admin/users/999999/reset").status_code == 404


def test_password_change_and_deactivation_kill_links(
    client: TestClient, anon: TestClient, ann: User, sign_in: SignIn
) -> None:
    t = reset(client, ann)
    body = {"current_password": PW, "new_password": "another long phrase"}
    assert sign_in(ann).post("/api/auth/password", json=body).status_code == 204
    assert dead(anon, t)
    t = reset(client, ann)
    hers = sign_in(ann)
    assert patch(client, ann, is_active=False).json()["is_active"] is False
    assert hers.get("/api/auth/me").status_code == 401
    r = client.post(f"/api/admin/users/{ann.id}/reset")
    assert (r.status_code, r.json()["detail"]) == (409, "account_deactivated")
    assert patch(client, ann, is_active=True).json()["is_active"]
    assert dead(anon, t)  # reactivation does not bring it back


def test_deactivated_during_accept_is_a_dead_link(
    client: TestClient, anon: TestClient, ann: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    t, hash_password, before = reset(client, ann), passwords.hash_password, ann.password_hash

    def slow(password: str) -> str:
        assert patch(client, ann, is_active=False).status_code == 200
        return hash_password(password)

    monkeypatch.setattr(invites, "hash_password", slow)
    assert accept(anon, t).status_code == 404
    assert ann.password_hash == before


def test_the_last_active_admin_stays(
    client: TestClient, user: User, make_user: MakeUser, ann: User
) -> None:
    make_user("off@x.io", Role.admin, is_active=False)  # doesn't count
    for body in ({"role": "user"}, {"is_active": False}):
        r = patch(client, user, **body)
        assert (r.status_code, r.json()["detail"]) == (409, "last_admin")
    assert client.get("/api/auth/me").json()["role"] == "admin"
    assert patch(client, ann, role="admin").json()["role"] == "admin"
    assert patch(client, user, role="user").status_code == 200
    assert client.get("/api/admin/users").status_code == 403  # at once
    assert patch(client, ann, role="user").status_code == 403


@pytest.mark.parametrize("change", [{"role": "user"}, {"is_active": False}])
def test_links_of_a_former_admin_die(
    client: TestClient,
    anon: TestClient,
    user: User,
    ann: User,
    make_user: MakeUser,
    sign_in: SignIn,
    change: dict[str, object],
) -> None:
    eve = make_user("eve@x.io", Role.admin)
    hers = sign_in(eve)
    planted, takeover = token(hers, "new@x.io", "admin"), reset(hers, user)
    mine = token(sign_in(user), "bob@x.io")
    assert patch(sign_in(user), eve, **change).status_code == 200
    assert dead(anon, planted) and dead(anon, takeover)
    assert lookup(anon, mine).status_code == 200


def test_an_admin_demoted_while_the_request_waits_leaves_no_link(
    client: TestClient, user: User, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = users._lock

    def demoted_meanwhile(s: Session, request: Request, me: User) -> dict[int, User]:
        me.role = Role.user
        return lock(s, request, me)

    monkeypatch.setattr(users, "_lock", demoted_meanwhile)
    assert invite(client).status_code == 403
    assert db.scalar(select(Invite.id)) is None


def test_an_admin_signed_out_while_the_request_waits_leaves_no_link(
    client: TestClient, user: User, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = users._lock

    def signed_out_meanwhile(s: Session, request: Request, me: User) -> dict[int, User]:
        drop_sessions(s, me.id)
        return lock(s, request, me)

    monkeypatch.setattr(users, "_lock", signed_out_meanwhile)
    assert invite(client).status_code == 401
    assert db.scalar(select(Invite.id)) is None


def test_own_password_is_not_reset_by_a_link(client: TestClient, user: User) -> None:
    r = client.post(f"/api/admin/users/{user.id}/reset")
    assert (r.status_code, r.json()["detail"]) == (409, "own_account")
    assert client.get("/api/auth/me").status_code == 200


def test_recovering_an_admin_account_kills_the_links_it_created(
    client: TestClient, anon: TestClient, ann: User, sign_in: SignIn
) -> None:
    patch(client, ann, role="admin")
    planted = token(sign_in(ann), "eve@x.io", "admin")
    recovery = reset(client, ann)
    assert dead(anon, planted) and lookup(anon, recovery).status_code == 200
    planted = token(sign_in(ann), "eve@x.io", "admin")
    body = {"current_password": PW, "new_password": "another long phrase"}
    assert sign_in(ann).post("/api/auth/password", json=body).status_code == 204
    assert dead(anon, planted)


def test_token_calls_are_rate_limited(anon: TestClient) -> None:
    codes = [lookup(anon, "x").status_code for _ in range(TOKEN_PER_IP)]
    assert set(codes) == {404}
    for r in (lookup(anon, "x"), accept(anon, "x")):
        assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_accept_replaces_the_session_in_the_browser(
    client: TestClient, user: User, db: Session
) -> None:
    """An admin who opens the link themselves becomes the new user, with one session."""
    assert accept(client, token(client)).status_code == 204
    assert client.get("/api/auth/me").json()["email"] == "bob@x.io"
    assert db.scalar(select(UserSession.id).where(UserSession.user_id == user.id)) is None


def test_access_log_hides_invite_tokens() -> None:
    def line(path: str) -> str:
        args = ("127.0.0.1:1", "GET", path, "1.1", 200)
        rec = logging.LogRecord("uvicorn.access", 20, "", 0, '%s - "%s %s HTTP/%s" %d', args, None)
        assert redact_invites(rec)
        return rec.getMessage()

    assert redact_invites in logging.getLogger("uvicorn.access").filters
    for path in ("/invite/s3cret", "//invite/s3cret?x=s3cret", "/INVITE/s3cret/more"):
        assert "s3cret" not in line(path) and "[redacted]" in line(path)
    assert line("/vacancies/1") == '127.0.0.1:1 - "GET /vacancies/1 HTTP/1.1" 200'
