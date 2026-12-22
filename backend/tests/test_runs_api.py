import asyncio
from collections.abc import Iterator
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.runs import get_fetcher
from app.fetchers import FixtureFetcher
from app.main import app
from app.models import Role, ScrapeRun, Source
from app.services import scheduler
from app.sources_config import load_sources


@pytest.fixture
def api(client: TestClient) -> Iterator[TestClient]:
    app.dependency_overrides[get_fetcher] = lambda: FixtureFetcher(load_sources())
    yield client  # `client` clears the overrides


def test_run_all(api, db: Session):
    r = api.post("/api/runs")
    assert r.status_code == 200
    body = r.json()
    assert set(body["per_source"]) == {"dou-frontend", "djinni-javascript"}
    assert body["per_source"]["dou-frontend"]["found"] > 0
    assert body["errors"] == {}
    assert body.keys() == {"per_source", "errors"}  # nothing about anyone's profile
    assert len(db.scalars(select(ScrapeRun)).all()) == 2


def test_a_user_reads_sources_but_cannot_change_or_run_them(api, make_user, sign_in, db: Session):
    bob = sign_in(make_user("bob@x.io", Role.user))
    for method, url in (
        ("POST", "/api/runs"),
        ("POST", "/api/sources/dou-frontend/run"),
        ("PATCH", "/api/sources/dou-frontend"),
    ):
        r = bob.request(method, url, json={"enabled": False})
        assert (r.status_code, r.json()["detail"]) == (403, "admin_required"), url
    assert db.scalars(select(Source)).all() == [] == db.scalars(select(ScrapeRun)).all()
    assert bob.get("/api/runs").json() == []
    assert bob.get("/api/sources").json() == api.get("/api/sources").json()


def test_run_one_source(api, db: Session):
    r = api.post("/api/sources/dou-frontend/run")
    assert r.status_code == 200
    assert set(r.json()["per_source"]) == {"dou-frontend"}
    assert [s.name for s in db.scalars(select(Source))] == ["dou-frontend"]


def test_run_unknown_source_404(api):
    assert api.post("/api/sources/nope/run").status_code == 404


def test_run_disabled_source_409(api, db: Session):
    r = api.post("/api/sources/linkedin-alerts/run")
    assert r.status_code == 409
    assert "disabled" in r.json()["detail"]
    assert db.scalars(select(ScrapeRun)).all() == []


@pytest.mark.parametrize("url", ["/api/runs", "/api/sources/dou-frontend/run"])
def test_busy_409(api, db: Session, url):
    with scheduler.exclusive():
        r = api.post(url)
    assert r.status_code == 409
    assert "in progress" in r.json()["detail"]
    assert db.scalars(select(ScrapeRun)).all() == []


def test_list_runs_newest_first_and_limit(api, db: Session):
    src = Source(name="dou-frontend", kind="dou")
    db.add(src)
    db.flush()
    t = datetime(2026, 1, 1)
    db.add_all(
        [
            ScrapeRun(source_id=src.id, started_at=t, found_count=1),
            ScrapeRun(source_id=src.id, started_at=t, found_count=2),  # same time: id breaks tie
            ScrapeRun(source_id=src.id, started_at=datetime(2026, 2, 1), error="boom"),
        ]
    )
    db.commit()
    rows = api.get("/api/runs").json()
    assert [(r["found_count"], r["error"]) for r in rows] == [(0, "boom"), (2, None), (1, None)]
    assert rows[0]["source"] == "dou-frontend"
    assert len(api.get("/api/runs", params={"limit": 1}).json()) == 1


@pytest.mark.parametrize("limit", [0, 201])
def test_list_runs_limit_bounds(api, limit):
    assert api.get("/api/runs", params={"limit": limit}).status_code == 422


def test_list_sources_before_and_after_a_run(api):
    before = {s["name"]: s for s in api.get("/api/sources").json()}
    assert set(before) == {"dou-frontend", "djinni-javascript", "linkedin-alerts"}
    assert before["linkedin-alerts"]["enabled"] is False
    assert before["dou-frontend"]["scraper"] == "DouScraper"
    assert all(s["last_run_at"] is None and s["last_status"] is None for s in before.values())

    api.post("/api/sources/dou-frontend/run")
    after = {s["name"]: s for s in api.get("/api/sources").json()}
    assert after["dou-frontend"]["last_run_at"] is not None
    assert after["dou-frontend"]["last_status"] == "ok"
    assert after["dou-frontend"]["last_error"] is None
    assert after["djinni-javascript"]["last_run_at"] is None


def test_get_fetcher_is_the_shared_fetcher(monkeypatch):
    monkeypatch.setattr(scheduler, "_fetcher", None)
    assert get_fetcher() is scheduler.shared_fetcher()
    asyncio.run(scheduler.close_shared_fetcher())


@pytest.mark.parametrize("url", ["/api/runs", "/api/sources/dou-frontend/run"])
def test_foreign_origin_403(api, db: Session, url):
    r = api.post(url, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert db.scalars(select(ScrapeRun)).all() == []


@pytest.mark.parametrize("origin", ["http://localhost:4200", "http://testserver"])
def test_allowed_or_same_origin_200(api, origin):
    assert api.post("/api/runs", headers={"Origin": origin}).status_code == 200


def test_rebinding_host_is_rejected(api, db: Session):
    host = "evil.example:8000"
    r = api.post("/api/runs", headers={"Host": host, "Origin": f"http://{host}"})
    assert r.status_code == 400
    assert db.scalars(select(ScrapeRun)).all() == []
    assert api.get("/api/runs", headers={"Host": "127.0.0.1:8100"}).status_code == 200


def test_toggle_source_off_and_on(api, db: Session):
    r = api.patch("/api/sources/djinni-javascript", json={"enabled": False})
    assert r.status_code == 200
    assert (r.json()["enabled"], r.json()["enabled_in_config"]) == (False, True)
    listed = {s["name"]: s for s in api.get("/api/sources").json()}
    assert listed["djinni-javascript"]["enabled"] is False
    assert listed["linkedin-alerts"]["enabled_in_config"] is False

    assert set(api.post("/api/runs").json()["per_source"]) == {"dou-frontend"}
    r = api.post("/api/sources/djinni-javascript/run")
    assert (r.status_code, r.json()["detail"]) == (409, "Source is disabled")

    assert api.patch("/api/sources/djinni-javascript", json={"enabled": True}).json()["enabled"]
    assert "djinni-javascript" in api.post("/api/runs").json()["per_source"]


def test_toggle_on_cannot_override_yaml(api):
    assert (
        api.patch("/api/sources/linkedin-alerts", json={"enabled": True}).json()["enabled"] is False
    )


def test_toggle_rejects_a_non_bool(api):
    assert api.patch("/api/sources/dou-frontend", json={"enabled": "false"}).status_code == 422


def test_toggle_unknown_source_404(api):
    assert api.patch("/api/sources/nope", json={"enabled": False}).status_code == 404


def test_toggle_unknown_scraper_409(api, monkeypatch):
    monkeypatch.setattr("app.api.runs.all_scrapers", dict)
    assert api.patch("/api/sources/dou-frontend", json={"enabled": False}).status_code == 409


def test_toggle_foreign_origin_403(api):
    r = api.patch(
        "/api/sources/dou-frontend",
        json={"enabled": False},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403


def test_list_sources_next_run_at(api, monkeypatch):
    assert all(s["next_run_at"] is None for s in api.get("/api/sources").json())  # no scheduler

    t0 = datetime(2026, 1, 1, 12, 0)
    s = scheduler.Scheduler(load_sources(), lambda _: asyncio.sleep(0), {}, now=lambda: t0)
    monkeypatch.setattr(scheduler, "_current", s)
    api.patch("/api/sources/djinni-javascript", json={"enabled": False})
    got = {x["name"]: x["next_run_at"] for x in api.get("/api/sources").json()}
    assert datetime.fromisoformat(got["dou-frontend"]) == s.due["dou-frontend"]
    assert got["djinni-javascript"] is None  # switched off in the UI
    assert got["linkedin-alerts"] is None  # disabled in sources.yaml
