"""Alembic migrations keep the data of a DB created before ADR 0005 (main at dbefcfdb4289), and
the whole chain runs base -> head -> base on Postgres (ADR 0011 §5)."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config

from alembic import command
from app.config import settings
from app.db import create_database, make_engine, scratch_url
from app.filters.profile import FilterProfile, KeywordRule, WorkFormatPrefs

BEFORE = "dbefcfdb4289"  # last revision before the ADR 0005 schema
COPIED = "70bda7258306"  # saved_filters copied into filter_profiles, not yet dropped
ALEMBIC_DIR = Path(__file__).parents[1] / "alembic"


@pytest.fixture
def engine(monkeypatch: pytest.MonkeyPatch) -> Iterator[sa.Engine]:
    url = scratch_url("_migrations")
    create_database(url, fresh=True)
    # alembic/env.py reads it
    monkeypatch.setattr(settings, "database_url", url.render_as_string(hide_password=False))
    eng = make_engine(url)
    yield eng
    eng.dispose()


@pytest.fixture
def cfg() -> Config:
    c = Config()  # no ini file: env.py would otherwise reset the logging config
    c.set_main_option("script_location", str(ALEMBIC_DIR))
    return c


def _rows(engine: sa.Engine, sql: str) -> list[sa.Row]:
    with engine.connect() as c:
        return list(c.execute(sa.text(sql)))


def _length(engine: sa.Engine, table: str, column: str) -> int:
    cols = {c["name"]: c["type"] for c in sa.inspect(engine).get_columns(table)}
    return int(cols[column].length)


def _seed_before(engine: sa.Engine) -> None:
    """Rows as the app wrote them at BEFORE."""
    common = (
        "url, title, company, description, tags, first_seen_at, last_seen_at, status, notes, "
        "dedupe_key"
    )
    vals = "'u', 't', 'c', '', '[]', '2026-12-01', '2026-12-01', 'new', '', 'k'"
    with engine.begin() as c:
        c.execute(
            sa.text(
                "INSERT INTO sources (id, kind, name, enabled, config) VALUES "
                "(1, 'dou', 'dou-frontend', true, '{}'), "
                "(2, 'linkedin', 'linkedin-alerts', false, '{}')"
            )
        )
        c.execute(
            sa.text(
                f"INSERT INTO vacancies (id, source, external_id, is_remote, {common}) VALUES "
                f"(1, 'dou', 'a', true, {vals}), (2, 'djinni', 'b', false, {vals}), "
                f"(3, 'linkedin', 'c', false, {vals})"
            )
        )


def test_upgrade_keeps_sources_and_vacancies(engine: sa.Engine, cfg: Config) -> None:
    command.upgrade(cfg, BEFORE)
    _seed_before(engine)
    command.upgrade(cfg, "head")
    assert _rows(engine, "SELECT id, kind, name FROM sources ORDER BY id") == [
        (1, "dou", "dou-frontend"),
        (2, "linkedin", "linkedin-alerts"),
    ]
    assert _rows(engine, "SELECT id, source FROM vacancies ORDER BY id") == [
        (1, "dou"),
        (2, "djinni"),
        (3, "linkedin"),
    ]
    assert _length(engine, "vacancies", "source") == _length(engine, "sources", "kind") == 50
    command.downgrade(cfg, BEFORE)
    assert _length(engine, "vacancies", "source") == _length(engine, "sources", "kind") == 20
    assert len(_rows(engine, "SELECT id FROM vacancies")) == 3
    assert len(_rows(engine, "SELECT id FROM sources")) == 2


def test_is_remote_becomes_work_format_and_back(engine: sa.Engine, cfg: Config) -> None:
    command.upgrade(cfg, BEFORE)
    _seed_before(engine)
    command.upgrade(cfg, "head")
    # true -> remote; false used to encode "unknown", so it becomes null, never "office".
    assert _rows(
        engine,
        "SELECT id, work_format, provenance, description_is_full, missed_runs, closed_at, "
        "reposted_from FROM vacancies ORDER BY id",
    ) == [
        (1, "remote", {}, False, 0, None, None),
        (2, None, {}, False, 0, None, None),
        (3, None, {}, False, 0, None, None),
    ]
    with engine.begin() as c:
        c.execute(sa.text("UPDATE vacancies SET work_format = 'hybrid' WHERE id = 3"))
    command.downgrade(cfg, BEFORE)
    assert _rows(engine, "SELECT id, is_remote, title FROM vacancies ORDER BY id") == [
        (1, True, "t"),
        (2, False, "t"),
        (3, False, "t"),
    ]
    assert "work_format" not in {c["name"] for c in sa.inspect(engine).get_columns("vacancies")}


FULL = {
    "q": "python",
    "include": ["angular", "rxjs"],
    "exclude": ["php"],
    "sources": ["dou"],
    "remote": True,
    "location": "Kyiv",
    "salary_min": 3000,
    "seniority": ["senior", "Senior++"],
    "employment_type": ["full-time", "gig"],
    "status": ["new"],
    "days": 7,
    "exclude_companies": ["Evil Corp"],
    "show_duplicates": True,
}


def test_saved_filters_copied_into_filter_profiles(engine: sa.Engine, cfg: Config) -> None:
    command.upgrade(cfg, BEFORE)
    with engine.begin() as c:
        c.execute(
            sa.text(
                "INSERT INTO saved_filters (id, name, criteria, notify) VALUES (:i, :n, :c, :t)"
            ),
            [
                {"i": 1, "n": "Angular remote", "c": json.dumps(FULL), "t": True},
                {"i": 2, "n": "Empty", "c": "{}", "t": False},
                {"i": 3, "n": "Not remote", "c": json.dumps({"remote": False}), "t": False},
            ],
        )
    command.upgrade(cfg, COPIED)
    rows = _rows(engine, "SELECT name, profile, notify, is_active FROM filter_profiles ORDER BY id")
    assert [(r.name, r.notify, r.is_active) for r in rows] == [
        ("Angular remote", True, False),
        ("Empty", False, False),
        ("Not remote", False, False),
    ]
    full, empty, not_remote = (r.profile for r in rows)  # psycopg returns json as a dict
    assert not {"q", "sources", "status", "show_duplicates"} & full.keys()  # no profile field
    p = FilterProfile.model_validate(full)
    assert p.name == "Angular remote" and p.notify
    assert p.must_have == KeywordRule(keywords=["angular", "rxjs"], mode="any")
    assert p.exclude_keywords == ["php"]
    assert p.company_blacklist == ["Evil Corp"]
    assert p.work_format == WorkFormatPrefs(
        remote_ok=True, hybrid_ok=False, office_ok=False, my_locations=["Kyiv"]
    )
    assert p.seniority == ["senior"] and p.employment_types == ["full-time"]
    assert p.salary is not None and p.salary.min == 3000
    assert p.max_age_days == 7
    # Nothing configured: every filter unset, so nothing is hidden.
    for blank in (empty, not_remote):
        assert FilterProfile.model_validate(blank) == FilterProfile(name=blank["name"])
    # saved_filters is untouched here (dropped by the next revision); downgrade removes only
    # the new tables.
    assert len(_rows(engine, "SELECT id FROM saved_filters")) == 3
    command.downgrade(cfg, BEFORE)
    assert len(_rows(engine, "SELECT id FROM saved_filters")) == 3
    assert not {"filter_profiles", "filter_decisions"} & set(sa.inspect(engine).get_table_names())


def test_saved_filters_dropped(engine: sa.Engine, cfg: Config) -> None:
    command.upgrade(cfg, "head")
    assert "saved_filters" not in sa.inspect(engine).get_table_names()
    command.downgrade(cfg, COPIED)  # recreated empty: profiles -> criteria loses data
    assert _rows(engine, "SELECT id FROM saved_filters") == []


def test_chain_runs_base_head_base(engine: sa.Engine, cfg: Config) -> None:
    command.upgrade(cfg, "head")
    cols = {c["name"]: c["type"] for c in sa.inspect(engine).get_columns("vacancies")}
    assert type(cols["tags"]).__name__ == "JSONB"
    command.downgrade(cfg, "base")
    assert set(sa.inspect(engine).get_table_names()) == {"alembic_version"}
    command.upgrade(cfg, "head")
