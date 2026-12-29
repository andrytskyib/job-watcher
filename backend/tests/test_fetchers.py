"""PoliteFetcher / FixtureFetcher (never hits the network: httpx.MockTransport)."""

import asyncio
import gzip
from collections.abc import AsyncIterator, Callable

import httpx
import pytest

from app.config import settings
from app.fetchers import (
    FIXTURES,
    ROBOTS_TTL,
    FixtureFetcher,
    PoliteFetcher,
    ResponseTooLarge,
    UnexpectedEncoding,
)
from app.sources_config import CONFIG_PATH, SourcesFile, load_sources

UA = "job-watcher-test/1.0"
PAGE = "https://example.com/jobs"
Handler = Callable[[httpx.Request], httpx.Response]


class Env:
    """A fake clock that only moves when the fetcher sleeps (or a test advances it)."""

    def __init__(
        self,
        handler: Handler,
        *,
        cache_ttl: float = 600,
        max_bytes: int = 5 * 1024 * 1024,
        total_timeout: float = 60,
    ) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []
        self.seen: list[httpx.Request] = []

        def handle(req: httpx.Request) -> httpx.Response:
            self.seen.append(req)
            return handler(req)

        async def sleep(s: float) -> None:
            self.sleeps.append(s)
            self.now += s
            await asyncio.sleep(0)  # yield, so concurrent callers really interleave

        # follow_redirects=True on the client must not matter: the fetcher follows by hand.
        client = httpx.AsyncClient(transport=httpx.MockTransport(handle), follow_redirects=True)
        self.f = PoliteFetcher(
            UA,
            2,
            client=client,
            sleep=sleep,
            clock=lambda: self.now,
            cache_ttl=cache_ttl,
            max_bytes=max_bytes,
            total_timeout=total_timeout,
        )

    def get(self, *urls: str) -> list[str]:
        async def go() -> list[str]:
            return [await self.f.get_text(u) for u in urls]

        return asyncio.run(go())

    def paths(self) -> list[str]:
        return [r.url.path for r in self.seen]


def site(robots: httpx.Response | None = None, page: httpx.Response | None = None) -> Handler:
    def handle(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return robots or httpx.Response(404)
        return page or httpx.Response(200, text=f"page {req.url.path}")

    return handle


def test_robots_404_allows_and_sends_our_user_agent() -> None:
    env = Env(site())
    assert env.get(PAGE) == ["page /jobs"]
    assert env.paths() == ["/robots.txt", "/jobs"]
    assert all(r.headers["User-Agent"] == UA for r in env.seen)


def test_robots_disallow_raises_without_page_request() -> None:
    env = Env(site(httpx.Response(200, text="User-agent: *\nDisallow: /jobs\n")))
    with pytest.raises(PermissionError, match="disallows"):
        env.get(PAGE)
    assert env.paths() == ["/robots.txt"]


def test_robots_500_refuses() -> None:
    env = Env(site(httpx.Response(500)))
    with pytest.raises(RuntimeError, match="returned 500"):
        env.get(PAGE)
    assert env.paths() == ["/robots.txt"]


def test_robots_fetched_once_per_host_and_delay_enforced() -> None:
    env = Env(site(httpx.Response(200, text="User-agent: *\nDisallow: /private\n")))
    env.get(PAGE, "https://example.com/other")
    assert env.paths() == ["/robots.txt", "/jobs", "/other"]
    assert env.sleeps == [2, 2]  # no clock movement between requests: full delay each time


def test_robots_reread_after_ttl() -> None:
    robots = ["User-agent: *\nDisallow:\n"]

    def handle(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=robots[0] if req.url.path == "/robots.txt" else "ok")

    env = Env(handle)
    fetched_at = env.now
    env.get(PAGE)
    robots[0] = "User-agent: *\nDisallow: /jobs\n"
    env.now = fetched_at + ROBOTS_TTL - 10
    env.get("https://example.com/jobs?x=1")  # robots.txt still cached: allowed
    env.now = fetched_at + ROBOTS_TTL
    with pytest.raises(PermissionError, match="disallows"):
        env.get("https://example.com/jobs?x=2")
    assert env.paths().count("/robots.txt") == 2


def test_no_sleep_after_enough_time() -> None:
    env = Env(site())
    env.get(PAGE)
    env.now += 5
    env.get("https://example.com/other")
    assert env.sleeps == [2]  # only between robots.txt and the first page


def test_cache_hit_then_expiry_refetches() -> None:
    env = Env(site(), cache_ttl=60)
    env.get(PAGE, PAGE)
    assert env.paths() == ["/robots.txt", "/jobs"]
    env.now += 61
    env.get(PAGE)
    assert env.paths() == ["/robots.txt", "/jobs", "/jobs"]


def test_params_are_sent_and_part_of_cache_key() -> None:
    env = Env(site())

    async def go() -> None:
        await env.f.get_text(PAGE, {"category": "Front End"})
        await env.f.get_text(PAGE, {"category": "Python"})

    asyncio.run(go())
    assert [r.url.params.get("category") for r in env.seen[1:]] == ["Front End", "Python"]


def test_non_2xx_page_raises() -> None:
    env = Env(site(page=httpx.Response(503)))
    with pytest.raises(httpx.HTTPStatusError):
        env.get(PAGE)


def test_content_length_over_cap_raises() -> None:
    env = Env(site(page=httpx.Response(200, content=b"x" * 100)), max_bytes=50)
    with pytest.raises(ResponseTooLarge, match="Content-Length"):
        env.get(PAGE)


def test_streamed_body_over_cap_raises() -> None:
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(10):
            yield b"x" * 10

    env = Env(site(page=httpx.Response(200, content=chunks())), max_bytes=50)
    with pytest.raises(ResponseTooLarge, match="body over"):
        env.get(PAGE)


def redirects(location: Callable[[str], str | None]) -> Handler:
    """robots.txt disallows /private; location(path) -> Location header, or None = 200."""

    def handle(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private\n")
        loc = location(req.url.path)
        if loc is None:
            return httpx.Response(200, text=f"landed {req.url.path}")
        return httpx.Response(302, headers={"Location": loc}, text="hop body")

    return handle


def test_same_host_redirect_is_followed_with_delay() -> None:
    env = Env(redirects(lambda p: "/new" if p == "/jobs" else None))
    assert env.get(PAGE) == ["landed /new"]
    assert env.paths() == ["/robots.txt", "/jobs", "/new"]
    assert env.sleeps == [2, 2]


def test_redirect_to_disallowed_path_is_never_requested() -> None:
    env = Env(redirects(lambda p: "/private/x" if p == "/jobs" else None))
    with pytest.raises(PermissionError, match="disallows"):
        env.get(PAGE)
    assert "/private/x" not in env.paths()


def test_cross_host_redirect_never_requests_foreign_host() -> None:
    env = Env(redirects(lambda p: "https://evil.test/jobs" if p == "/jobs" else None))
    with pytest.raises(RuntimeError, match="other origin"):
        env.get(PAGE)
    assert {r.url.host for r in env.seen} == {"example.com"}


def test_non_http_redirect_raises() -> None:
    env = Env(redirects(lambda p: "ftp://example.com/x" if p == "/jobs" else None))
    with pytest.raises(RuntimeError, match="other origin"):
        env.get(PAGE)


@pytest.mark.parametrize(
    "target", ["https://example.com:8443/jobs2", "http://example.com/jobs2"], ids=["port", "http"]
)
def test_redirect_changing_port_or_downgrading_scheme_raises(target: str) -> None:
    env = Env(redirects(lambda p: target if p == "/jobs" else None))
    with pytest.raises(RuntimeError, match="other origin"):
        env.get(PAGE)
    assert "/jobs2" not in env.paths()


def test_non_http_initial_url_raises_before_any_request() -> None:
    env = Env(site())
    with pytest.raises(ValueError, match="only http"):
        env.get("file:///etc/passwd")
    assert env.seen == []


def test_identity_encoding_sent_and_injected_client_not_mutated() -> None:
    env = Env(site())
    env.get(PAGE)
    assert all(r.headers["Accept-Encoding"] == "identity" for r in env.seen)
    assert env.f._client.headers["User-Agent"] != UA


def test_too_many_redirects_raises() -> None:
    env = Env(redirects(lambda p: f"/r{len(p)}"))  # /jobs -> /r5 -> /r3 -> /r3 ...
    with pytest.raises(RuntimeError, match="more than 5 redirects"):
        env.get(PAGE)
    assert len(env.seen) == 1 + 6


def test_malformed_content_length_is_ignored() -> None:
    page = httpx.Response(200, headers={"Content-Length": "abc"}, content=b"x" * 100)
    env = Env(site(page=page), max_bytes=50)
    with pytest.raises(ResponseTooLarge, match="body over"):
        env.get(PAGE)


def test_slow_response_times_out() -> None:
    async def slow() -> AsyncIterator[bytes]:
        await asyncio.sleep(1)
        yield b"late"

    env = Env(site(page=httpx.Response(200, content=slow())), total_timeout=0.01)
    with pytest.raises(TimeoutError, match="no complete response"):
        env.get(PAGE)


def test_expired_cache_entries_are_dropped() -> None:
    env = Env(site(), cache_ttl=60)
    env.get(PAGE)
    env.now += 61
    env.get("https://example.com/other")
    assert [k[0] for k in env.f._cache] == ["https://example.com/other"]


def test_from_config_and_aclose() -> None:
    cfg = load_sources(CONFIG_PATH)
    f = PoliteFetcher.from_config(cfg)
    assert (f.user_agent, f.min_delay) == (
        cfg.defaults.user_agent,
        cfg.defaults.rate_limit.min_delay_seconds,
    )
    asyncio.run(f.aclose())


def test_fixture_fetcher_serves_dou_fixture() -> None:
    cfg = load_sources()
    dou = next(s for s in cfg.sources if s.name == "dou-frontend")
    f = FixtureFetcher(cfg)
    expected = (FIXTURES / "dou" / "feed.xml").read_text("utf-8")
    assert asyncio.run(f.get_text(dou.base_url, dou.params)) == expected
    with pytest.raises(ValueError, match="no fixture configured"):
        asyncio.run(f.get_text("https://unknown.test/"))


def sources(*fixtures: tuple[str, str]) -> SourcesFile:
    return SourcesFile.model_validate(
        {
            "defaults": {"user_agent": UA},
            "sources": [
                {
                    "name": f"s{i}",
                    "scraper": "X",
                    "base_url": PAGE,
                    "params": {"c": c},
                    "fixture": fx,
                }
                for i, (c, fx) in enumerate(fixtures)
            ],
        }
    )


def test_fixture_fetcher_keys_by_params() -> None:
    f = FixtureFetcher(sources(("a", "dou/feed.xml"), ("b", "djinni/page.html")))
    for c, fx in (("a", "dou/feed.xml"), ("b", "djinni/page.html")):
        assert asyncio.run(f.get_text(PAGE, {"c": c})) == (FIXTURES / fx).read_text("utf-8")


def test_fixture_fetcher_rejects_path_escape() -> None:
    f = FixtureFetcher(sources(("a", "../../app/fetchers.py")))
    with pytest.raises(ValueError, match="escapes"):
        asyncio.run(f.get_text(PAGE, {"c": "a"}))


def test_concurrent_same_url_fetches_once() -> None:
    env = Env(site())

    async def go() -> list[str]:
        return list(await asyncio.gather(env.f.get_text(PAGE), env.f.get_text(PAGE)))

    assert asyncio.run(go()) == ["page /jobs", "page /jobs"]
    assert env.paths() == ["/robots.txt", "/jobs"]


def test_compressed_answer_despite_identity_is_refused() -> None:
    gz = httpx.Response(200, content=gzip.compress(b"page"), headers={"Content-Encoding": "gzip"})
    with pytest.raises(UnexpectedEncoding, match="compressed"):
        Env(site(page=gz)).get(PAGE)


@pytest.mark.parametrize(
    "url", ["https://elsewhere.example/jobs", "http://djinni.co/jobs/", "https://djinni.co:8443/"]
)
def test_from_config_fetches_only_configured_origins(url: str) -> None:
    f = PoliteFetcher.from_config(load_sources())
    with pytest.raises(PermissionError, match="not a configured source"):
        asyncio.run(f.get_text(url))
    asyncio.run(f.aclose())


def test_from_config_lets_every_configured_source_through() -> None:
    cfg = load_sources(CONFIG_PATH)
    ok = httpx.MockTransport(lambda req: httpx.Response(404 if "robots" in req.url.path else 200))
    f = PoliteFetcher.from_config(cfg, httpx.AsyncClient(transport=ok))
    f.min_delay = 0
    for s in cfg.sources:
        if httpx.URL(s.base_url).scheme == "https":
            assert asyncio.run(f.get_text(s.base_url)) == ""
    asyncio.run(f.aclose())


def test_from_config_refuses_a_delay_under_2_s_outside_e2e(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = load_sources()
    cfg.defaults.rate_limit.min_delay_seconds = 0.5
    with pytest.raises(ValueError, match="be polite"):
        PoliteFetcher.from_config(cfg)
    monkeypatch.setattr(settings, "app_env", "e2e")
    asyncio.run(PoliteFetcher.from_config(cfg).aclose())
