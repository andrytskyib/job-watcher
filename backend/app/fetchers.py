"""Fetcher implementations: PoliteFetcher (network) and FixtureFetcher (offline runs, tests)."""

import asyncio
import time
import urllib.robotparser
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Self

import httpx

from app.sources_config import SourcesFile

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


class ResponseTooLarge(ValueError):
    """The body exceeds max_bytes: pages are untrusted input, never parse it."""


class UnexpectedEncoding(ValueError):
    """A compressed body although we asked for identity: its real size is unknown, never read."""


def robots_allows(robots_txt: str | None, url: str, user_agent: str) -> bool:
    """None = robots.txt is absent (404): everything is allowed, as urllib's parser does."""
    if robots_txt is None:
        return True
    robots = urllib.robotparser.RobotFileParser()
    robots.parse(robots_txt.splitlines())
    return robots.can_fetch(user_agent, url)


Key = tuple[str, tuple[tuple[str, str], ...]]
MAX_REDIRECTS = 5
ROBOTS_TTL = 24 * 3600.0  # seconds: a new Disallow is honoured within a day


def cache_key(url: str, params: dict[str, Any] | None) -> Key:
    return url, tuple(sorted((k, str(v)) for k, v in (params or {}).items()))


class PoliteFetcher:
    """robots.txt per host, >= min_delay between requests to a host, a TTL cache, a size cap.

    One fetcher per process (scheduler.shared_fetcher), so delays and caches hold across runs;
    robots.txt is re-read every ROBOTS_TTL (24 h)."""

    def __init__(
        self,
        user_agent: str,
        min_delay: float,
        *,
        max_bytes: int = 5 * 1024 * 1024,
        cache_ttl: float = 600,
        total_timeout: float = 60,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.user_agent, self.min_delay = user_agent, min_delay
        self.max_bytes, self.cache_ttl, self.total_timeout = max_bytes, cache_ttl, total_timeout
        self._client = client or httpx.AsyncClient(timeout=30)
        # Per request, so an injected client is never mutated. identity, and a compressed
        # answer is refused below: the size cap then counts the bytes actually received.
        self._headers = {"User-Agent": user_agent, "Accept-Encoding": "identity"}
        self._sleep, self._clock = sleep, clock
        # robots.txt URL -> (clock() when fetched, body; None = 404)
        self._robots: dict[str, tuple[float, str | None]] = {}
        self._last: dict[str, float] = {}  # host -> clock() at the end of the last request
        # ponytail: in-memory cache; disk cache if runs restart often
        self._cache: dict[Key, tuple[float, str]] = {}
        # ponytail: one global lock serialises all hosts; per-host locks if max_concurrency > 1
        self._lock = asyncio.Lock()

    @classmethod
    def from_config(cls, cfg: SourcesFile) -> Self:
        return cls(cfg.defaults.user_agent, cfg.defaults.rate_limit.min_delay_seconds)

    async def aclose(self) -> None:
        await self._client.aclose()

    def _cached(self, key: Key) -> str | None:
        hit = self._cache.get(key)
        return hit[1] if hit and self._clock() - hit[0] < self.cache_ttl else None

    async def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        if httpx.URL(url).scheme not in ("http", "https"):
            raise ValueError(f"{url}: only http(s) URLs are fetched")
        key = cache_key(url, params)
        if (text := self._cached(key)) is not None:
            return text
        async with self._lock:
            if (text := self._cached(key)) is not None:  # filled while we waited
                return text
            resp, text = await self._follow(httpx.URL(url).copy_merge_params(params or {}))
        resp.raise_for_status()
        now = self._clock()
        self._cache = {k: v for k, v in self._cache.items() if now - v[0] < self.cache_ttl}
        self._cache[key] = (now, text)
        return text

    async def _follow(self, url: httpx.URL, *, robots: bool = True) -> tuple[httpx.Response, str]:
        """GET following same-origin redirects by hand, robots-checking every hop."""
        for _ in range(MAX_REDIRECTS + 1):
            if robots:
                await self._check_robots(url)
            resp, text = await self._download(url)
            if not resp.is_redirect:
                return resp, text
            nxt = url.join(resp.headers["Location"])
            if (nxt.scheme, nxt.host, nxt.port) != (url.scheme, url.host, url.port):
                raise RuntimeError(f"{url} redirected to {nxt}: other origin, not followed")
            url = nxt
        raise RuntimeError(f"{url}: more than {MAX_REDIRECTS} redirects")

    async def _check_robots(self, url: httpx.URL) -> None:
        robots = url.copy_with(path="/robots.txt", query=None, fragment=None)
        robots_url = str(robots)
        hit = self._robots.get(robots_url)
        if hit is None or self._clock() - hit[0] >= ROBOTS_TTL:
            resp, body = await self._follow(robots, robots=False)
            if resp.status_code not in (200, 404):
                raise RuntimeError(
                    f"{robots_url} returned {resp.status_code}: refusing to fetch {url}"
                )
            self._robots[robots_url] = (self._clock(), body if resp.status_code == 200 else None)
        if not robots_allows(self._robots[robots_url][1], str(url), self.user_agent):
            raise PermissionError(f"robots.txt disallows {url}")

    async def _download(self, url: httpx.URL) -> tuple[httpx.Response, str]:
        """One polite GET, no redirects; the body is read only up to max_bytes."""
        wait = self._last.get(url.host, float("-inf")) + self.min_delay - self._clock()
        if wait > 0:
            await self._sleep(wait)
        try:
            async with asyncio.timeout(self.total_timeout):
                async with self._client.stream(
                    "GET", url, headers=self._headers, follow_redirects=False
                ) as resp:
                    if resp.is_redirect:
                        return resp, ""  # never read a hop's body
                    if resp.headers.get("Content-Encoding", "identity").lower() != "identity":
                        raise UnexpectedEncoding(f"{url}: compressed despite identity, not read")
                    length = resp.headers.get("Content-Length", "")
                    if length.isdigit() and int(length) > self.max_bytes:
                        raise ResponseTooLarge(f"{url}: Content-Length over {self.max_bytes} bytes")
                    body = bytearray()
                    async for chunk in resp.aiter_bytes():
                        body += chunk
                        if len(body) > self.max_bytes:
                            raise ResponseTooLarge(f"{url}: body over {self.max_bytes} bytes")
                    return resp, body.decode(resp.encoding or "utf-8", errors="replace")
        except TimeoutError:
            raise TimeoutError(f"{url}: no complete response in {self.total_timeout} s") from None
        finally:
            self._last[url.host] = self._clock()


class FixtureFetcher:
    """Serves each source's saved fixture by (base_url, params): offline runs and tests."""

    def __init__(self, sources: SourcesFile) -> None:
        self.by_key = {
            cache_key(s.base_url, s.params): s.fixture for s in sources.sources if s.fixture
        }

    async def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        fixture = self.by_key.get(cache_key(url, params))
        if fixture is None:
            raise ValueError(f"no fixture configured for {url} {params or {}}")
        path = (FIXTURES / fixture).resolve()
        if not path.is_relative_to(FIXTURES):
            raise ValueError(f"fixture path escapes the fixtures dir: {fixture}")
        return path.read_text("utf-8")
