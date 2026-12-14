"""APP_ENV=e2e wiring (app/e2e.py): test routes exist only in e2e mode."""

import asyncio
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import e2e, models
from app.api import vacancies
from app.config import settings
from app.main import app as dev_app
from app.services import scheduler
from app.sources_config import CONFIG_PATH, load_sources


def test_test_routes_absent_in_dev_mode():
    assert settings.app_env == "dev"
    c = TestClient(dev_app)
    assert c.post("/__test__/reset").status_code == 404
    assert c.get("/__fake_sources__/dou/feed.xml").status_code == 404


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(e2e, "DB_DIR", tmp_path)
    monkeypatch.setattr(e2e, "_engines", {})
    monkeypatch.setattr(e2e, "_clocks", {})
    monkeypatch.setattr(models, "fake_now", None)
    app = FastAPI()
    app.include_router(vacancies.router)
    e2e.mount_e2e(app)
    return TestClient(app, headers={"x-e2e-worker": "0"})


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


def test_reset_drops_the_shared_fetcher(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(scheduler, "_fetcher", None)
    first = scheduler.shared_fetcher()
    assert client.post("/__test__/reset").status_code == 204
    assert scheduler._fetcher is None  # its response cache is gone with it
    assert scheduler.shared_fetcher() is not first
    asyncio.run(scheduler.close_shared_fetcher())
