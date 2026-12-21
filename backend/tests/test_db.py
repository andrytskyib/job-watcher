"""Scratch databases (tests, e2e workers, run-once) never reach the app's data (ADR 0011 §8)."""

import pytest
from sqlalchemy import make_url

from app.config import settings
from app.db import scratch_url


def test_scratch_url_appends_the_suffix_to_the_test_database() -> None:
    assert settings.test_database_url
    base = make_url(settings.test_database_url)
    assert scratch_url("_runonce").database == f"{base.database}_runonce"


def test_scratch_url_refuses_the_app_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "test_database_url", settings.database_url)
    with pytest.raises(RuntimeError, match="refusing to use the app database"):
        scratch_url()


def test_scratch_url_needs_test_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "test_database_url", None)
    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL is not set"):
        scratch_url()
