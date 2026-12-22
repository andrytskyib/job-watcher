"""Password hashing: stdlib scrypt (ADR 0010 §2). Stored as `scrypt$N$r$p$<salt b64>$<key b64>`.

Callers are sync (`def` routes, the CLI): a hash takes ~0.2 s of CPU and 128 MiB."""

import hashlib
import hmac
import secrets
import threading
from base64 import b64decode, b64encode

from fastapi import HTTPException

N, R, P = 2**17, 8, 1  # OWASP's scrypt minimum; tests lower N (conftest)
MAXMEM = 256 * 2**20  # OpenSSL's default cap (32 MiB) is below what N needs
MIN_LENGTH, MAX_LENGTH = 12, 128
SLOT_WAIT = 2.0

_slots = threading.BoundedSemaphore(2)  # parallel sign-ins can't pin 40 x 128 MiB


class HashingBusy(HTTPException):
    def __init__(self) -> None:
        super().__init__(503, "The server is busy; try again", {"Retry-After": "5"})


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    if not _slots.acquire(timeout=SLOT_WAIT):
        raise HashingBusy
    try:
        return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=MAXMEM, dklen=32)
    finally:
        _slots.release()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = _scrypt(password, salt, N, R, P)
    return f"scrypt${N}${R}${P}${b64encode(salt).decode()}${b64encode(key).decode()}"


def _parse(stored: str) -> tuple[int, int, int, bytes, bytes] | None:
    try:
        scheme, n, r, p, salt, key = stored.split("$")
        if scheme != "scrypt":
            return None
        return int(n), int(r), int(p), b64decode(salt), b64decode(key)
    except ValueError:
        return None


def verify(password: str, stored: str | None) -> bool:
    """No (usable) hash costs the same scrypt call, so timing doesn't tell which emails exist."""
    parsed = _parse(stored) if stored else None
    if parsed is None:
        _scrypt(password, bytes(16), N, R, P)
        return False
    n, r, p, salt, key = parsed
    return hmac.compare_digest(_scrypt(password, salt, n, r, p), key)


def outdated(stored: str) -> bool:
    """Hashed with other parameters than today's: replace it on the next sign-in."""
    parsed = _parse(stored)
    return parsed is None or parsed[:3] != (N, R, P)
