"""robots.txt handling of the one network tool (never hits the network: MockTransport)."""

import httpx
import pytest

from app.fetchers import robots_allows
from scripts.refresh_fixtures import fetch

UA = "JobWatcher/0.1 (personal, non-commercial job monitor)"
URL = "https://example.com/jobs?x=1"


def test_missing_robots_allows_everything() -> None:
    assert robots_allows(None, "https://example.com/jobs", UA)


def test_disallow_is_respected() -> None:
    txt = "User-agent: *\nDisallow: /jobs\n"
    assert not robots_allows(txt, URL, UA)
    assert robots_allows(txt, "https://example.com/about", UA)


def _fetch(robots: httpx.Response, seen: list[httpx.Request], page_host: str = "example.com"):
    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.path == "/robots.txt":
            return robots
        if req.url.host != page_host:
            return httpx.Response(302, headers={"Location": f"https://{page_host}/jobs"})
        return httpx.Response(200, text="<rss/>")

    client = httpx.Client(transport=httpx.MockTransport(handle), follow_redirects=True)
    return fetch(URL, UA, client=client, delay=0)


def test_robots_404_fetches_page_with_our_user_agent() -> None:
    seen: list[httpx.Request] = []
    assert _fetch(httpx.Response(404), seen) == "<rss/>"
    assert [r.url.path for r in seen] == ["/robots.txt", "/jobs"]
    assert all(r.headers["User-Agent"] == UA for r in seen)


@pytest.mark.parametrize(
    "robots", [httpx.Response(503), httpx.Response(200, text="User-agent: *\nDisallow: /\n")]
)
def test_robots_error_or_disallow_aborts_before_the_page(robots: httpx.Response) -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(SystemExit):
        _fetch(robots, seen)
    assert [r.url.path for r in seen] == ["/robots.txt"]


def test_redirect_to_another_host_aborts() -> None:
    with pytest.raises(SystemExit, match="another host"):
        _fetch(httpx.Response(404), [], page_host="elsewhere.example")
