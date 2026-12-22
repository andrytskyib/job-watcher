"""Sign-in, sessions, CSRF and access (ADR 0010 §2-§7)."""

import logging
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import auth as auth_mod
from app import main, models
from app.auth import current_user, digest
from app.config import settings
from app.db import get_db
from app.models import Role, User, UserSession
from app.services import passwords
from app.services.rate_limit import LOGIN_PER_EMAIL, LOGIN_PER_IP, PASSWORD_PER_USER
from tests.conftest import ORIGIN

PW = "correct horse battery"
COOKIE = "jw_session"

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


def login(c: TestClient, email: str = "ann@x.io", password: str = PW):
    return c.post("/api/auth/login", json={"email": email, "password": password})


def sessions(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(UserSession)) or 0


# --- every route -------------------------------------------------------------------------

PUBLIC = {
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/logout"),
    ("POST", "/api/invites/lookup"),
    ("POST", "/api/invites/accept"),
    ("GET", "/api/health"),
}


def _api_routes() -> Iterator[tuple[str, APIRoute]]:
    def walk(routes: Iterable[object]) -> Iterator[APIRoute]:
        for r in routes:
            if isinstance(r, APIRoute):
                yield r
            elif (router := getattr(r, "original_router", None)) is not None:
                yield from walk(router.routes)

    for r in walk(main.app.routes):
        if r.path.startswith("/api"):
            for m in r.methods:
                yield m, r


def _needs_session(route: APIRoute) -> bool:
    todo = [route.dependant]
    while todo:
        d = todo.pop()
        if d.call is current_user:
            return True
        todo += d.dependencies
    return False


def test_every_api_route_needs_a_session(anon: TestClient) -> None:
    routes = list(_api_routes())
    documented = {(m.upper(), p) for p, ops in main.app.openapi()["paths"].items() for m in ops}
    assert {(m, r.path) for m, r in routes} == documented  # the walk misses none
    assert {(m, r.path) for m, r in routes if not _needs_session(r)} == PUBLIC
    for method, r in routes:
        if (method, r.path) not in PUBLIC:
            path = r.path.format(**dict.fromkeys(r.param_convertors, "1"))
            assert anon.request(method, path).status_code == 401, (method, path)


@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE", "PUT"])
@pytest.mark.parametrize("origin", [None, "null", "https://evil.example", "http://testserver.evil"])
def test_cross_origin_writes_are_refused(
    client: TestClient, method: str, origin: str | None
) -> None:
    del client.headers["Origin"]
    headers = {"Origin": origin} if origin else {}
    for path in ("/api/profiles/1", "/api/auth/logout", "/api/auth/login", "/nope"):
        r = client.request(method, path, headers=headers)
        assert r.status_code == 403, path
    assert client.get("/api/auth/me").status_code == 200  # still signed in, GETs unaffected


def test_a_body_must_be_json(anon: TestClient) -> None:
    form = {"email": "ann@x.io", "password": PW}
    assert anon.post("/api/auth/login", data=form).status_code == 415
    assert anon.post("/api/auth/login", content=b"{}").status_code == 415
    chunks = iter([b"{}"])  # chunked: no Content-Length
    assert anon.post("/api/auth/login", content=chunks).status_code == 415


def test_security_headers_on_every_answer(
    anon: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    for r in (
        anon.get("/api/health"),
        anon.get("/api/auth/me"),
        anon.get("/api/health", headers={"Host": "evil.example"}),
        anon.post("/api/runs", headers={"Origin": "https://evil.example"}),
    ):
        csp = r.headers["content-security-policy"]
        assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert "strict-transport-security" not in r.headers
    docs = anon.get("/docs").headers["content-security-policy"]
    assert docs == "frame-ancestors 'none'"  # they load scripts from a CDN
    monkeypatch.setattr(settings, "app_env", "prod")
    r = anon.get("/api/health")
    assert r.headers["strict-transport-security"] == "max-age=31536000"


def test_bracketed_ipv6_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "allowed_hosts", ["[::1]", "::1"])
    c = TestClient(main.create_app())
    codes = [c.get("/api/health", headers={"Host": h}).status_code for h in ("[::1]:8000", "[::2]")]
    assert codes == [200, 400]


def test_prod_has_no_docs_and_secure_host_cookies(
    db: Session, ann: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "app_env", "prod")
    app = main.create_app()
    app.dependency_overrides[get_db] = lambda: db
    c = TestClient(app, headers=ORIGIN)
    assert [c.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")] == [404] * 3
    cookie = login(c).headers["set-cookie"]
    assert cookie.startswith("__Host-jw_session=")
    assert {"Secure", "HttpOnly", "Path=/"} <= set(cookie.split("; "))
    assert "domain" not in cookie.lower()


# --- sign-in -----------------------------------------------------------------------------


def test_login_me_logout(anon: TestClient, ann: User, db: Session) -> None:
    assert anon.get("/api/auth/me").status_code == 401
    r = login(anon, "  Ann@X.io ")
    assert r.status_code == 204
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Max-Age=2592000" in cookie
    assert "Secure" not in cookie  # plain HTTP on loopback in dev
    token = anon.cookies[COOKIE]
    assert db.scalars(select(UserSession.id)).all() == [digest(token)]  # never the token
    assert anon.get("/api/auth/me").json() == {"id": ann.id, "email": "ann@x.io", "role": "user"}
    assert ann.last_login_at is not None
    assert anon.post("/api/auth/logout").status_code == 204
    assert COOKIE not in anon.cookies and sessions(db) == 0
    assert anon.post("/api/auth/logout").status_code == 204  # also without a session


def test_wrong_email_and_wrong_password_look_the_same(anon: TestClient, ann: User) -> None:
    a, b = login(anon, "nobody@x.io"), login(anon, password="wrong password")
    assert (
        (a.status_code, a.json())
        == (b.status_code, b.json())
        == (
            401,
            {"detail": "Email or password is incorrect."},
        )
    )
    assert "set-cookie" not in a.headers


def test_an_unknown_email_costs_a_hash(
    anon: TestClient, ann: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    real = passwords._scrypt
    monkeypatch.setattr(passwords, "_scrypt", lambda *a: calls.append(a[2]) or real(*a))
    login(anon, "nobody@x.io")
    login(anon, password="wrong password")
    assert calls == [16, 16]  # one each, same parameters


def test_deactivated_only_after_a_correct_password(
    anon: TestClient, ann: User, db: Session
) -> None:
    ann.is_active = False
    db.commit()
    assert login(anon, password="wrong password").status_code == 401
    r = login(anon)
    assert (r.status_code, r.json()["detail"]) == (403, "account_deactivated")
    assert sessions(db) == 0


@pytest.mark.parametrize("email", ["", "no-at", "a\x00b@x.io", "аnn@x.io", "a" * 320 + "@x.io"])
def test_malformed_email_is_422(anon: TestClient, email: str) -> None:
    assert login(anon, email).status_code == 422


def test_login_limits(anon: TestClient, ann: User) -> None:
    for _ in range(LOGIN_PER_EMAIL):
        assert login(anon, password="wrong password").status_code == 401
    r = login(anon)
    assert r.status_code == 429 and 0 < int(r.headers["retry-after"]) <= 900
    # The address still has attempts left for other emails, up to its own limit.
    for i in range(LOGIN_PER_IP - LOGIN_PER_EMAIL - 1):
        assert login(anon, f"u{i}@x.io").status_code == 401
    assert login(anon, "last@x.io").status_code == 429


def test_a_success_clears_the_email_counter(anon: TestClient, ann: User) -> None:
    for _ in range(3):
        for _ in range(LOGIN_PER_EMAIL - 1):
            assert login(anon, password="wrong password").status_code == 401
        assert login(anon).status_code == 204


def test_no_free_hash_slot_is_503(
    anon: TestClient, ann: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(passwords, "SLOT_WAIT", 0.01)
    with passwords._slots, passwords._slots:
        r = login(anon)
    assert (r.status_code, r.headers["retry-after"]) == (503, "5")
    assert login(anon).status_code == 204


def test_login_replaces_an_outdated_hash(
    anon: TestClient, ann: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(passwords, "N", 32)
    assert login(anon).status_code == 204
    assert ann.password_hash.startswith("scrypt$32$8$1$")
    assert passwords.verify(PW, ann.password_hash)


# --- sessions ----------------------------------------------------------------------------


def test_every_sign_in_is_a_new_session(anon: TestClient, ann: User, db: Session) -> None:
    login(anon)
    first = anon.cookies[COOKIE]
    login(anon)
    assert anon.cookies[COOKIE] != first
    assert sessions(db) == 1  # the one it came with is gone


def test_idle_and_absolute_expiry(
    ann: User, sign_in: SignIn, db: Session, clock: list[datetime]
) -> None:
    c = sign_in(ann)
    for _ in range(4):  # used every 6 days: never idle
        clock[0] += timedelta(days=6)
        assert c.get("/api/auth/me").status_code == 200
    clock[0] += timedelta(days=6)  # day 30: absolute
    assert c.get("/api/auth/me").status_code == 401
    assert sessions(db) == 0
    c = sign_in(ann)
    clock[0] += timedelta(days=7)
    assert c.get("/api/auth/me").status_code == 401
    assert sessions(db) == 0


def test_last_seen_is_written_at_most_hourly(
    ann: User, sign_in: SignIn, db: Session, clock: list[datetime]
) -> None:
    c, start = sign_in(ann), clock[0]
    seen = lambda: db.scalar(select(UserSession.last_seen_at))  # noqa: E731
    clock[0] += timedelta(minutes=59)
    c.get("/api/auth/me")
    assert seen() == start
    clock[0] += timedelta(minutes=1)
    c.get("/api/auth/me")
    assert seen() == clock[0]


def test_sign_in_purges_expired_sessions(
    anon: TestClient, ann: User, sign_in: SignIn, db: Session, clock: list[datetime]
) -> None:
    sign_in(ann)
    clock[0] += auth_mod.IDLE
    login(anon)
    assert sessions(db) == 1


def test_deactivation_signs_out_at_once(ann: User, sign_in: SignIn, db: Session) -> None:
    c = sign_in(ann)
    ann.is_active = False
    db.commit()
    assert c.get("/api/auth/me").status_code == 401
    assert sessions(db) == 0


def test_require_admin(make_user: MakeUser, ann: User) -> None:
    boss = make_user("boss@x.io", Role.admin)
    assert auth_mod.require_admin(boss) is boss
    with pytest.raises(HTTPException) as e:
        auth_mod.require_admin(ann)
    assert (e.value.status_code, e.value.detail) == (403, "admin_required")


# --- password change ---------------------------------------------------------------------


def change(c: TestClient, current: str = PW, new: str = "another long phrase"):
    return c.post("/api/auth/password", json={"current_password": current, "new_password": new})


def test_password_change_rotates_and_signs_out_the_others(
    anon: TestClient, ann: User, sign_in: SignIn, db: Session
) -> None:
    here, there = sign_in(ann), sign_in(ann)
    old = here.cookies[COOKIE]
    assert change(here).status_code == 204
    assert here.cookies[COOKIE] != old
    assert here.get("/api/auth/me").status_code == 200
    assert there.get("/api/auth/me").status_code == 401
    assert sessions(db) == 1
    assert login(anon).status_code == 401
    assert login(anon, password="another long phrase").status_code == 204


def test_password_change_errors(ann: User, sign_in: SignIn) -> None:
    c = sign_in(ann)
    assert [change(c, new=n).status_code for n in ("x" * 11, "x" * 129)] == [422, 422]
    r = change(c, current="wrong password")
    assert (r.status_code, r.json()["detail"]) == (400, "Current password is incorrect.")
    for _ in range(PASSWORD_PER_USER - 1):
        change(c, current="wrong password")
    r = change(c)
    assert r.status_code == 429 and "retry-after" in r.headers
    assert c.get("/api/auth/me").status_code == 200


@pytest.fixture
def change_during_verify(monkeypatch: pytest.MonkeyPatch, db: Session, ann: User) -> str:
    """Another request changes ann's password right after this one verified the old one."""
    verify, new = passwords.verify, passwords.hash_password("someone else's phrase")

    def slow(password: str, stored: str | None) -> bool:
        ok = verify(password, stored)
        db.execute(
            update(User)
            .where(User.id == ann.id)
            .values(password_hash=new)
            .execution_options(synchronize_session=False)
        )
        return ok

    monkeypatch.setattr(passwords, "verify", slow)
    return new


def test_login_loses_to_a_concurrent_password_change(
    anon: TestClient,
    ann: User,
    db: Session,
    change_during_verify: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(passwords, "N", 32)  # outdated: a rehash must not restore the old one
    assert login(anon).status_code == 401
    assert sessions(db) == 0
    assert db.scalar(select(User.password_hash)) == change_during_verify


def test_password_change_loses_to_a_concurrent_one(
    ann: User, sign_in: SignIn, db: Session, change_during_verify: str
) -> None:
    c = sign_in(ann)
    assert change(c).status_code == 401
    assert db.scalar(select(User.password_hash)) == change_during_verify


def test_password_change_loses_to_a_concurrent_sign_out(
    ann: User, sign_in: SignIn, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, verify, before = sign_in(ann), passwords.verify, ann.password_hash

    def slow(password: str, stored: str | None) -> bool:
        db.execute(delete(UserSession))
        return verify(password, stored)

    monkeypatch.setattr(passwords, "verify", slow)
    assert change(c).status_code == 401
    assert db.scalar(select(User.password_hash)) == before
    assert sessions(db) == 0


def test_validation_errors_do_not_echo_passwords(ann: User, sign_in: SignIn) -> None:
    c = sign_in(ann)
    short = change(c, new="short-pw")
    missing = c.post("/api/auth/login", json={"password": PW})
    for r in (short, missing):
        assert r.status_code == 422 and set(r.json()["detail"][0]) == {"type", "loc", "msg"}
        assert "short-pw" not in r.text and PW not in r.text


def test_an_unencodable_password_is_422(anon: TestClient) -> None:
    raw = '{"email": "ann@x.io", "password": "' + "\\ud800" * 12 + '"}'
    r = anon.post("/api/auth/login", content=raw, headers={"Content-Type": "application/json"})
    assert r.status_code == 422


def test_login_logs_no_secrets(
    anon: TestClient, ann: User, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="app"):
        login(anon)
    assert PW not in caplog.text and anon.cookies[COOKIE] not in caplog.text
