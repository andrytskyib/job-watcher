"""robots.txt handling of the one network tool (never hits the network: MockTransport)."""

from pathlib import Path

import httpx
import pytest

from app.config import settings
from app.fetchers import robots_allows
from app.sources_config import load_sources
from scripts import refresh_fixtures
from scripts.refresh_fixtures import fetch, main

UA = "JobWatcher/0.1 (personal, non-commercial job monitor)"
URL = "https://example.com/jobs?x=1"


def test_missing_robots_allows_everything() -> None:
    assert robots_allows(None, "https://example.com/jobs", UA)


def test_disallow_is_respected() -> None:
    txt = "User-agent: *\nDisallow: /jobs\n"
    assert not robots_allows(txt, URL, UA)
    assert robots_allows(txt, "https://example.com/about", UA)


@pytest.fixture(autouse=True)
def _no_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "app_env", "e2e")


def _fetch(
    robots: httpx.Response, seen: list[httpx.Request], page_host: str = "example.com"
) -> str:
    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.path == "/robots.txt":
            return robots
        if req.url.path == "/jobs":
            return httpx.Response(302, headers={"Location": f"https://{page_host}/list"})
        return httpx.Response(200, text="<rss/>")

    cfg = load_sources()
    cfg.defaults.rate_limit.min_delay_seconds = 0  # allowed: the autouse fixture sets e2e
    cfg.sources[0].base_url = "https://example.com/jobs"
    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return fetch(cfg, "https://example.com/jobs", {"x": "1"}, client=client)


def test_robots_404_fetches_page_with_our_user_agent() -> None:
    seen: list[httpx.Request] = []
    assert _fetch(httpx.Response(404), seen) == "<rss/>"
    assert [r.url.path for r in seen] == ["/robots.txt", "/jobs", "/list"]
    assert all(r.headers["User-Agent"] == UA for r in seen)


@pytest.mark.parametrize(
    "robots", [httpx.Response(503), httpx.Response(200, text="User-agent: *\nDisallow: /\n")]
)
def test_robots_error_or_disallow_aborts_before_the_page(robots: httpx.Response) -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(SystemExit, match="not fetched"):
        _fetch(robots, seen)
    assert [r.url.path for r in seen] == ["/robots.txt"]


def test_redirect_to_another_host_is_never_requested() -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(SystemExit, match="other origin"):
        _fetch(httpx.Response(404), seen, page_host="elsewhere.example")
    assert {r.url.host for r in seen} == {"example.com"}


def test_fixture_path_escaping_the_fixtures_dir_stops_before_any_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = load_sources()
    cfg.sources[0].fixture = f"../../../{tmp_path.name}-escaped.xml"
    monkeypatch.setattr(refresh_fixtures, "load_sources", lambda: cfg)
    monkeypatch.setattr(refresh_fixtures, "fetch", lambda *a, **k: pytest.fail("fetched"))
    with pytest.raises(SystemExit, match="escapes the fixtures dir"):
        main([cfg.sources[0].name])
