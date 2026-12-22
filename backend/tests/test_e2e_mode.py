"""APP_ENV=e2e wiring (app/e2e.py): test routes exist only in e2e mode."""

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, make_url

from app import db, e2e, models
from app.api import vacancies
from app.auth import current_user
from app.config import settings
from app.main import app as dev_app
from app.services import scheduler
from app.services.rate_limit import limiter
from app.sources_config import CONFIG_PATH, load_sources


def test_test_routes_absent_in_dev_mode():
    assert settings.app_env == "dev"
    c = TestClient(dev_app, headers={"Origin": "http://testserver"})
    assert c.post("/__test__/reset").status_code == 404
    assert c.get("/__fake_sources__/dou/feed.xml").status_code == 404


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(e2e, "DB_NAME", "e2e_unit_w")  # never a live Playwright worker's DB
    engines: dict[str, Engine] = {}
    monkeypatch.setattr(e2e, "_engines", engines)
    monkeypatch.setattr(e2e, "_clocks", {})
    monkeypatch.setattr(models, "fake_now", None)
    for name in ("_failing", "_fetchers"):
        monkeypatch.setattr(e2e, name, {})
    monkeypatch.setattr(e2e, "_running", set())
    monkeypatch.setattr(scheduler, "exclusive", scheduler.exclusive)  # mount_e2e swaps it
    monkeypatch.setattr(db.SessionLocal, "kw", dict(db.SessionLocal.kw))  # mount_e2e rebinds it
    app = FastAPI()
    app.include_router(vacancies.router)
    e2e.mount_e2e(app)
    # These tests are about the wiring: any worker, signed in. test_user_route covers sessions.
    app.dependency_overrides[current_user] = lambda: models.User(id=1, role=models.Role.admin)
    yield TestClient(app, headers={"x-e2e-worker": "0"})
    for engine in engines.values():
        engine.dispose()


def test_e2e_mode_never_binds_the_app_database(client: TestClient):
    """Code that opens SessionLocal itself (scheduler, seed) gets a scratch DB (ADR 0011 §8)."""
    bound = db.SessionLocal.kw["bind"].url.database
    assert bound == db.scratch_url("e2e_unit_w0").database
    assert bound != make_url(settings.database_url).database


def test_reset_seed_and_worker_isolation(client: TestClient):
    w1 = {"x-e2e-worker": "1"}
    assert client.post("/__test__/reset", headers=w1).status_code == 204
    r = client.post("/__test__/seed", headers=w1, json={"file": "base"})
    assert r.status_code == 200, r.text
    total = client.get("/api/vacancies", headers=w1).json()["total"]
    assert total > 10
    # Worker 2 (and the default worker 0) have their own empty DBs.
    assert client.get("/api/vacancies", headers={"x-e2e-worker": "2"}).json()["total"] == 0
    assert client.get("/api/vacancies").json()["total"] == 0
    client.post("/__test__/reset", headers=w1)
    assert client.get("/api/vacancies", headers=w1).json()["total"] == 0


def test_user_route_returns_a_working_session(client: TestClient):
    client.app.dependency_overrides.pop(current_user)
    client.post("/__test__/reset")
    assert client.get("/api/vacancies").status_code == 401
    body = {"email": "Ann@X.io", "role": "user", "password": "a long password"}
    r = client.post("/__test__/user", json=body)
    cookie = r.json()["cookie"]
    signed_in = {"Cookie": f"{cookie['name']}={cookie['value']}"}
    assert client.get("/api/vacancies", headers=signed_in).status_code == 200
    other_worker = signed_in | {"x-e2e-worker": "1"}
    assert client.get("/api/vacancies", headers=other_worker).status_code == 401
    client.post("/__test__/reset")
    assert client.get("/api/vacancies", headers=signed_in).status_code == 401


def test_seed_inline_computes_dedupe_key(client: TestClient):
    body = {"vacancies": [{"title": "Angular Dev", "company": "Acme LLC"}]}
    assert client.post("/__test__/seed", json=body).status_code == 200
    [v] = client.get("/api/vacancies").json()["items"]
    assert v["dedupe_key"] == "acme|angular dev"


@pytest.mark.parametrize("name", ["../secret", "base.json", "a/b", "", "x" * 65])
def test_seed_rejects_bad_file_names(client: TestClient, name: str):
    assert client.post("/__test__/seed", json={"file": name}).status_code == 422


def test_bad_worker_header_rejected(client: TestClient):
    assert client.get("/api/vacancies", headers={"x-e2e-worker": "../x"}).status_code == 400


def test_clock_is_per_worker(client: TestClient):
    r = client.post(
        "/__test__/clock", headers={"x-e2e-worker": "3"}, json={"now": "2030-01-01T12:00:00Z"}
    )
    assert r.json() == {"now": "2030-01-01T12:00:00"}
    client.post(
        "/__test__/seed", headers={"x-e2e-worker": "3"}, json={"vacancies": [{"title": "T"}]}
    )
    [v] = client.get("/api/vacancies", headers={"x-e2e-worker": "3"}).json()["items"]
    assert v["first_seen_at"] == "2030-01-01T12:00:00"
    assert models.utcnow().year != 2030  # outside a request: real clock


def test_seed_gives_state_to_one_user(client: TestClient):
    client.app.dependency_overrides.pop(current_user)
    client.post("/__test__/reset")
    ids = {}
    for email, role in (("a@x.io", "admin"), ("b@x.io", "user")):
        c = client.post("/__test__/user", json={"email": email, "role": role}).json()["cookie"]
        ids[email] = {"Cookie": f"{c['name']}={c['value']}"}
    row = {"title": "T", "status": "saved", "status_changed_at": "2030-01-01T12:00:00Z"}
    client.post("/__test__/seed", json={"vacancies": [row]})
    second = {"title": "U", "external_id": "u", "notes": "hi"}
    client.post("/__test__/seed", json={"vacancies": [second], "user": "b@x.io"})
    client.cookies.clear()

    def state(email: str) -> dict[str, tuple[str, str]]:
        items = client.get("/api/vacancies", headers=ids[email]).json()["items"]
        return {v["title"]: (v["status"], v["notes"]) for v in items}

    assert state("a@x.io") == {"T": ("saved", ""), "U": ("new", "")}
    assert state("b@x.io") == {"T": ("new", ""), "U": ("new", "hi")}
    r = client.post("/__test__/seed", json={"vacancies": [row], "user": "no@x.io"})
    assert r.status_code == 422


def test_reset_clears_the_rate_limits(client: TestClient):
    limiter.hit("login", ("nobody@x.io", 1))
    client.post("/__test__/reset")
    limiter.hit("login", ("nobody@x.io", 1))  # no TooManyAttempts


def test_list_cache_never_crosses_workers_or_resets(client: TestClient):
    """Frozen clock: rows in different worker DBs, or before and after a reset, share an id and
    last_seen_at. Each must get its own decision."""
    w1, w2 = {"x-e2e-worker": "1"}, {"x-e2e-worker": "2"}
    clock = {"now": "2030-01-01T12:00:00Z"}
    for h in (w1, w2):
        client.post("/__test__/clock", headers=h, json=clock)
    bad, ok = {"title": "T", "description": "gambling"}, {"title": "T"}
    client.post("/__test__/seed", headers=w1, json={"vacancies": [bad]})
    client.post("/__test__/seed", headers=w2, json={"vacancies": [ok]})

    def hidden(h: dict[str, str]) -> int:
        params = {"exclude_kw": ["gambling"], "tab": "filtered"}
        return client.get("/api/vacancies", headers=h, params=params).json()["total"]

    assert (hidden(w1), hidden(w2)) == (1, 0)
    client.post("/__test__/reset", headers=w1)
    client.post("/__test__/clock", headers=w1, json=clock)
    client.post("/__test__/seed", headers=w1, json={"vacancies": [ok]})
    assert hidden(w1) == 0


def test_fake_sources(client: TestClient):
    assert "<rss" in client.get("/__fake_sources__/dou/feed.xml").text
    assert client.get("/__fake_sources__/../../config/sources.yaml").status_code == 404
    client.post("/__test__/fake-source", json={"path": "dou/feed.xml", "status": 500})
    assert client.get("/__fake_sources__/dou/feed.xml").status_code == 500
    client.post("/__test__/fake-source", json={"path": "dou/feed.xml", "status": 200})
    assert client.get("/__fake_sources__/dou/feed.xml").status_code == 200


def test_sources_file_setting(monkeypatch: pytest.MonkeyPatch):
    e2e_file = CONFIG_PATH.with_name("sources.e2e.yaml")
    monkeypatch.setattr(settings, "sources_file", e2e_file)
    loaded = load_sources()
    assert [s.name for s in loaded.sources] == [s.name for s in load_sources(CONFIG_PATH).sources]
    assert all("127.0.0.1:8100" in s.base_url for s in loaded.sources if s.enabled)


def test_test_routes_require_worker_header(client):
    """Custom header = CORS preflight, so other sites can't trigger test routes."""
    r = client.post("/__test__/reset", headers={"x-e2e-worker": ""})
    assert r.status_code == 400
    bare = TestClient(client.app)
    assert bare.post("/__test__/reset").status_code == 403
    assert bare.get("/api/vacancies").status_code == 200  # app routes unaffected


def test_fake_source_status_is_bounded(client):
    assert (
        client.post(
            "/__test__/fake-source", json={"path": "dou/feed.xml", "status": 99999}
        ).status_code
        == 422
    )


def test_test_routes_are_loopback_only(client):
    remote = TestClient(client.app, client=("10.0.0.5", 1234), headers={"x-e2e-worker": "0"})
    assert remote.post("/__test__/reset").status_code == 403


class _StubFetcher:
    def __init__(self) -> None:
        self.urls: list[str] = []
        self.closed = False

    async def get_text(self, url: str, params=None) -> str:
        self.urls.append(url)
        return "ok"

    async def aclose(self) -> None:
        self.closed = True


def test_fake_source_failures_are_per_worker(client: TestClient):
    w1 = {"x-e2e-worker": "1"}
    client.post("/__test__/fake-source", headers=w1, json={"path": "dou/feed.xml", "status": 500})
    assert client.get("/__fake_sources__/w1/dou/feed.xml").status_code == 500
    assert client.get("/__fake_sources__/dou/feed.xml", headers=w1).status_code == 500
    assert client.get("/__fake_sources__/w0/dou/feed.xml").status_code == 200
    assert client.post("/__test__/reset").status_code == 204  # worker 0's reset
    assert client.get("/__fake_sources__/w1/dou/feed.xml").status_code == 500
    client.post("/__test__/reset", headers=w1)
    assert client.get("/__fake_sources__/w1/dou/feed.xml").status_code == 200


def test_runs_fetch_through_their_worker(client: TestClient):
    stubs = {"1": _StubFetcher(), "2": _StubFetcher()}
    e2e._fetchers.update(stubs)
    for w in stubs:
        token = e2e._worker.set(w)
        try:
            asyncio.run(e2e._WorkerFetcher().get_text("http://h:1/__fake_sources__/dou/feed.xml"))
        finally:
            e2e._worker.reset(token)
    assert stubs["1"].urls == ["http://h:1/__fake_sources__/w1/dou/feed.xml"]
    assert stubs["2"].urls == ["http://h:1/__fake_sources__/w2/dou/feed.xml"]
    client.post("/__test__/reset", headers={"x-e2e-worker": "1"})
    assert (stubs["1"].closed, stubs["2"].closed) == (True, False)
    assert set(e2e._fetchers) == {"2"}
    client.post(  # a new fake status drops that worker's cache too
        "/__test__/fake-source",
        headers={"x-e2e-worker": "2"},
        json={"path": "dou/feed.xml", "status": 500},
    )
    assert stubs["2"].closed and e2e._fetchers == {}


def test_close_fetchers_closes_every_worker(client: TestClient):
    stubs = [_StubFetcher(), _StubFetcher()]
    e2e._fetchers.update({"1": stubs[0], "2": stubs[1]})
    asyncio.run(e2e.close_fetchers())
    assert [s.closed for s in stubs] == [True, True] and e2e._fetchers == {}


def test_a_worker_builds_its_own_fetcher(client: TestClient):
    token = e2e._worker.set("4")
    try:
        f = e2e._WorkerFetcher()
        with pytest.raises(ValueError):  # reaches a real PoliteFetcher, no network needed
            asyncio.run(f.get_text("ftp://h/__fake_sources__/x"))
    finally:
        e2e._worker.reset(token)
    assert isinstance(e2e._fetchers.pop("4"), e2e.PoliteFetcher)


def test_run_lock_is_per_worker(client: TestClient):
    assert scheduler.exclusive is e2e._exclusive_per_worker
    t1 = e2e._worker.set("1")
    try:
        with scheduler.exclusive():
            with pytest.raises(scheduler.RunInProgress):
                with scheduler.exclusive():
                    pass
            t2 = e2e._worker.set("2")
            try:
                with scheduler.exclusive():
                    assert e2e._running == {"1", "2"}
            finally:
                e2e._worker.reset(t2)
    finally:
        e2e._worker.reset(t1)
    assert e2e._running == set()
