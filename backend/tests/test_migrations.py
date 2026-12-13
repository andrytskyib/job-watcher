"""Alembic migrations keep the data of a DB created before ADR 0005 (main at dbefcfdb4289)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config

from alembic import command
from app.config import settings

BEFORE = "dbefcfdb4289"  # last revision before the ADR 0005 schema
ALEMBIC_DIR = Path(__file__).parents[1] / "alembic"


@pytest.fixture
def engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sa.Engine]:
    url = f"sqlite:///{tmp_path / 'm.db'}"
    monkeypatch.setattr(settings, "database_url", url)  # alembic/env.py reads it
    eng = sa.create_engine(url)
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
                "(1, 'dou', 'dou-frontend', 1, '{}'), (2, 'linkedin', 'linkedin-alerts', 0, '{}')"
            )
        )
        c.execute(
            sa.text(
                f"INSERT INTO vacancies (id, source, external_id, is_remote, {common}) VALUES "
                f"(1, 'dou', 'a', 1, {vals}), (2, 'djinni', 'b', 0, {vals}), "
                f"(3, 'linkedin', 'c', 0, {vals})"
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
        (1, "remote", "{}", 0, 0, None, None),
        (2, None, "{}", 0, 0, None, None),
        (3, None, "{}", 0, 0, None, None),
    ]
    with engine.begin() as c:
        c.execute(sa.text("UPDATE vacancies SET work_format = 'hybrid' WHERE id = 3"))
    command.downgrade(cfg, BEFORE)
    assert _rows(engine, "SELECT id, is_remote, title FROM vacancies ORDER BY id") == [
        (1, 1, "t"),
        (2, 0, "t"),
        (3, 0, "t"),
    ]
    assert "work_format" not in {c["name"] for c in sa.inspect(engine).get_columns("vacancies")}
