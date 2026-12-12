import httpx
import pytest


def test_network_is_blocked_in_tests():
    with pytest.raises(RuntimeError, match="forbidden"):
        httpx.get("https://example.com", timeout=1)
