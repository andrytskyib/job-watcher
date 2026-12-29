"""The guard in conftest.py: event loops work on every OS, connections stay forbidden."""

import asyncio
import socket
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True, scope="module")
def _windows_socketpair() -> Iterator[None]:
    """Python's own socketpair, as on Windows. Module scope: set before the guard wraps it."""
    with pytest.MonkeyPatch.context() as m:
        m.setattr(socket, "socketpair", socket._fallback_socketpair)  # type: ignore[attr-defined]
        yield


def test_socketpair_works_and_connect_stays_forbidden() -> None:
    a, b = socket.socketpair()
    with a, b:
        a.sendall(b"x")
        assert b.recv(1) == b"x"
    with socket.socket() as s, pytest.raises(RuntimeError, match="forbidden"):
        s.connect(("127.0.0.1", 9))
    with pytest.raises(RuntimeError, match="forbidden"):
        socket.create_connection(("127.0.0.1", 9))


def test_event_loop_runs_but_cannot_connect() -> None:
    with pytest.raises(RuntimeError, match="forbidden"):
        asyncio.run(asyncio.open_connection("127.0.0.1", 9))
