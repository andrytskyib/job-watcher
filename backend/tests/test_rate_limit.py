import pytest
from starlette.requests import Request

from app.services import passwords, rate_limit
from app.services.rate_limit import WINDOW, RateLimiter, TooManyAttempts, client_ip


@pytest.fixture
def now() -> list[float]:
    return [0.0]


@pytest.fixture
def lim(now: list[float]) -> RateLimiter:
    return RateLimiter(lambda: now[0])


def refused(lim: RateLimiter, family: str, *limits: tuple[str, int]) -> int | None:
    """Seconds to wait, or None if the attempt was let through."""
    try:
        lim.hit(family, *limits)
    except TooManyAttempts as e:
        assert e.status_code == 429 and e.headers
        return int(e.headers["Retry-After"])
    return None


def test_fixed_window(lim: RateLimiter, now: list[float]) -> None:
    assert [refused(lim, "token", ("a", 2)) for _ in range(3)] == [None, None, 900]
    now[0] = WINDOW - 0.5
    assert refused(lim, "token", ("a", 2)) == 1
    assert refused(lim, "token", ("b", 2)) is None
    now[0] = WINDOW
    assert refused(lim, "token", ("a", 2)) is None


def test_first_limit_first_and_a_refusal_creates_no_key(lim: RateLimiter) -> None:
    assert refused(lim, "login", ("ip", 1), ("ip a", 5)) is None
    assert refused(lim, "login", ("ip", 1), ("ip b", 5)) == 900
    assert set(lim._hits) == {("login", "ip"), ("login", "ip a")}


def test_a_full_table_shares_one_budget(
    lim: RateLimiter, now: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rate_limit, "MAX_KEYS", 4)
    monkeypatch.setitem(rate_limit.OVERFLOW, "login", 3)
    for i in range(2):
        lim.hit("login", (f"ip{i}", 50), (f"ip{i} a", 5))
    # Two new keys, one attempt of the shared budget; a known key keeps its own counter.
    got = [refused(lim, "login", (f"new{i}", 50), (f"new{i} a", 5)) for i in range(4)]
    assert got == [None, None, None, 900]
    assert refused(lim, "login", ("ip0", 50)) is None
    assert refused(lim, "token", ("t", 1)) is None  # its own overflow bucket
    assert refused(lim, "password", ("7", 1)) is None  # never overflows
    assert ("password", "7") in lim._hits and ("login", "new0") not in lim._hits
    now[0] = WINDOW  # expired counters are swept
    assert refused(lim, "login", ("new9", 50)) is None
    assert set(lim._hits) == {("login", "new9")}


@pytest.mark.parametrize(
    ("host", "key"),
    [
        ("203.0.113.7", "203.0.113.7"),
        ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"),
        ("::ffff:203.0.113.7", "203.0.113.7"),
        ("testclient", "testclient"),
    ],
)
def test_client_ip(host: str, key: str) -> None:
    assert client_ip(Request({"type": "http", "client": (host, 1)})) == key


def test_real_hash_parameters(monkeypatch: pytest.MonkeyPatch) -> None:
    """The production cost runs within MAXMEM (the other tests lower N)."""
    monkeypatch.setattr(passwords, "N", 2**17)
    stored = passwords.hash_password("correct horse")
    assert stored.startswith("scrypt$131072$8$1$") and len(stored) <= 255
    assert passwords.verify("correct horse", stored) and not passwords.verify("wrong", stored)
    assert not passwords.outdated(stored)


@pytest.mark.parametrize("stored", ["", "junk", "argon2$1$2$3$a$b", "scrypt$x$8$1$AA==$AA=="])
def test_unusable_hashes_never_match(stored: str) -> None:
    assert not passwords.verify("", stored) and passwords.outdated(stored)
