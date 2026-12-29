"""robots.txt handling of the one network tool (never hits the network: MockTransport)."""

import json
from pathlib import Path

import httpx
import pytest
from selectolax.lexbor import LexborHTMLParser

from app.config import settings
from app.fetchers import robots_allows
from app.sources_config import load_sources
from scripts import refresh_fixtures
from scripts.refresh_fixtures import fetch, main, sanitize_html, sanitize_json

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


def test_html_keeps_the_first_items_and_no_token() -> None:
    ld = json.dumps([{"title": f"job {i} <b>x</b>"} for i in range(4)]).replace("</", "<\\/")
    cards = "".join(f'<div id="job-item-{i}">card {i}</div>' for i in range(4))
    page = (
        f'<body hx-headers=\'{{"X-CSRFToken": "s3cret"}}\'><script>var t=1</script>'
        f'<script type="application/ld+json">{ld}</script>{cards}</body>'
    )
    out = sanitize_html(page, max_items=2)
    tree = LexborHTMLParser(out)
    (script,) = tree.css("script")
    assert [x["title"] for x in json.loads(script.text())] == ["job 0 <b>x</b>", "job 1 <b>x</b>"]
    assert [d.text() for d in tree.css("div")] == ["card 0", "card 1"]
    assert "s3cret" not in out


def test_json_keeps_the_first_items_as_a_complete_feed_without_emails() -> None:
    jobs = [{"id": i, "description": "Пишіть: ann.b@mail.example.com."} for i in range(3)]
    out = sanitize_json(json.dumps({"data": jobs, "meta": {"page": 1, "total": 3}}), max_items=2)
    doc = json.loads(out)
    assert [j["id"] for j in doc["data"]] == [0, 1] and doc["meta"] == {"page": 1, "total": 2}
    assert "Пишіть: removed@example.com." in out and "ann.b" not in out
    assert sanitize_json(out, max_items=2) == out  # stable


def test_json_of_the_jobs_format_is_cut_the_same_way() -> None:
    jobs = [{"id": i} for i in range(3)]
    himalayas = json.loads(sanitize_json(json.dumps({"jobs": jobs, "totalCount": 155}), 2))
    assert himalayas == {"jobs": jobs[:2], "totalCount": 2}
    page = {"jobs": jobs, "jobCount": 3, "nextCursor": "t0ken", "hasMore": True}
    assert json.loads(sanitize_json(json.dumps(page), max_items=2)) == {
        "jobs": jobs[:2], "jobCount": 2, "nextCursor": None, "hasMore": False
    }  # fmt: skip


@pytest.mark.parametrize("fixture", ["x/feed.xml", "x/feed.json", "x/page.html"])
def test_the_fixture_suffix_picks_the_sanitizer(
    fixture: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = load_sources()
    cfg.sources[0].fixture = fixture
    monkeypatch.setattr(refresh_fixtures, "load_sources", lambda: cfg)
    monkeypatch.setattr(refresh_fixtures, "fixture_path", lambda rel: tmp_path / rel)
    raw = tmp_path / "raw"
    raw.write_text('{"data": [], "meta": {"total": 9}}', encoding="utf-8")
    main([cfg.sources[0].name, "--from-file", str(raw)])
    saved = (tmp_path / fixture).read_text(encoding="utf-8")
    assert ("<html>" in saved, "</rss>" in saved, '"total": 0' in saved) == (
        fixture.endswith("html"),
        fixture.endswith("xml"),
        fixture.endswith("json"),
    )
