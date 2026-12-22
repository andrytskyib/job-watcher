"""In-process rate limits for sign-in, link tokens and password changes (ADR 0010 §7)."""

import ipaddress
import math
import threading
import time
from collections.abc import Callable

from fastapi import HTTPException, Request

WINDOW = 15 * 60.0  # seconds, fixed windows
MAX_KEYS = 10_000
LOGIN_PER_IP, LOGIN_PER_EMAIL = 50, 5
TOKEN_PER_IP = 20
PASSWORD_PER_USER = 5
# Shared budget per family once the table is full; a family without one never overflows
# (password: at most one key per user).
OVERFLOW = {"login": LOGIN_PER_IP, "token": TOKEN_PER_IP}


class TooManyAttempts(HTTPException):
    def __init__(self, seconds: float) -> None:
        retry = str(max(1, math.ceil(seconds)))
        super().__init__(429, "Too many attempts; try again later", {"Retry-After": retry})


class RateLimiter:
    # ponytail: in-memory counters, lost on restart and per process; a shared store if the app
    # ever runs more than one process.
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: dict[tuple[str, str], tuple[int, float]] = {}  # -> (attempts, window end)

    def hit(self, family: str, *limits: tuple[str, int]) -> None:
        """Count one attempt against each (key, limit), in order; 429 at the first one that is
        used up (later keys are not touched). Call it before the expensive work."""
        with self._lock:
            now, overflowed = self._clock(), False
            for name, limit in limits:
                key = (family, name)
                count, end = self._live(key, now)
                if not count and family in OVERFLOW and self._full(now):
                    if overflowed:
                        continue  # one request, one overflow attempt
                    overflowed, key, limit = True, ("overflow", family), OVERFLOW[family]
                    count, end = self._live(key, now)
                if count >= limit:
                    raise TooManyAttempts(end - now)
                self._hits[key] = (count + 1, end)

    def clear(self, family: str, name: str) -> None:
        with self._lock:
            self._hits.pop((family, name), None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def _live(self, key: tuple[str, str], now: float) -> tuple[int, float]:
        hit = self._hits.get(key)
        if hit is not None and hit[1] > now:
            return hit
        self._hits.pop(key, None)
        return 0, now + WINDOW

    def _full(self, now: float) -> bool:
        if len(self._hits) >= MAX_KEYS:
            self._hits = {k: h for k, h in self._hits.items() if h[1] > now}
        return len(self._hits) >= MAX_KEYS


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    """The socket peer; IPv6 by its /64, since one host can hold a whole /64."""
    host = request.client.host if request.client else ""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network((ip.packed[:8] + bytes(8), 64)))
    return host
