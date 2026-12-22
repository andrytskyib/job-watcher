"""The one-time SQLite -> Postgres import (#22), at the revision the last SQLite files have."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config

from alembic import command
from app import cli
from app.config import settings
from app.db import create_database, make_engine, scratch_url
from app.import_sqlite import ImportRefused, import_sqlite

REV = "f2f0a98d88b0"
NOW = "2026-12-01 10:00:00.123456"
VACANCY = (
    "INSERT INTO vacancies (id, source, external_id, url, title, company, description, tags, "
    "first_seen_at, last_seen_at, status, status_changed_at, notes, dedupe_key, provenance, "
    "description_is_full, missed_runs, reposted_from) VALUES (:id, 'dou', :ext, 'u', :title, 'c', "
    "'', :tags, :now, :now, :status, :now, 'note', 'k', '{\"salary\": \"parsed\"}', 1, 0, :orig)"
)


@pytest.fixture
def engine(monkeypatch: pytest.MonkeyPatch) -> Iterator[sa.Engine]:
    url = scratch_url("migrations")
    create_database(url, fresh=True)
    monkeypatch.setattr(settings, "database_url", url.render_as_string(hide_password=False))
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
    command.upgrade(cfg, REV)
    eng = make_engine(url)
    yield eng
    eng.dispose()


@pytest.fixture
def old(tmp_path: Path, engine: sa.Engine) -> Path:
    """A SQLite file with the schema of REV, created from the reflected Postgres one."""
    path = tmp_path / "old.db"
    meta = sa.MetaData()
    meta.reflect(engine)
    for t in meta.tables.values():
        for c in t.c:
            c.server_default = None  # nextval(...), '{}'::json: not SQLite
    lite = sa.create_engine(f"sqlite:///{path}")
    meta.create_all(lite)
    with lite.begin() as c:
        c.execute(sa.text(f"INSERT INTO alembic_version VALUES ('{REV}')"))  # noqa: S608
        c.execute(
            sa.text(
                "INSERT INTO sources (id, kind, name, enabled, config) "
                "VALUES (3, 'dou', 'dou-frontend', 0, '{\"category\": \"Front End\"}')"
            )
        )
        c.execute(
            sa.text(VACANCY),
            [
                {"id": 7, "ext": "a", "title": "Розробник Python", "tags": json.dumps(["пайтон"]),
                 "now": NOW, "status": "saved", "orig": None},
                {"id": 9, "ext": "b", "title": "Repost", "tags": "[]",
                 "now": NOW, "status": "new", "orig": 7},
            ],
        )  # fmt: skip
        c.execute(
            sa.text(
                "INSERT INTO filter_profiles (id, name, profile, notify, is_active) "
                "VALUES (2, 'Main', '{\"seniority\": [\"senior\"]}', 1, 0)"
            )
        )
    lite.dispose()
    return path


def test_copies_rows_types_and_sequences(engine: sa.Engine, old: Path) -> None:
    counts = import_sqlite(old, engine)
    assert counts == {
        "sources": 1,
        "vacancies": 2,
        "filter_profiles": 1,
        "filter_decisions": 0,
        "scrape_runs": 0,
    }
    with engine.begin() as c:
        v = c.execute(sa.text("SELECT * FROM vacancies ORDER BY id")).all()
        assert [(r.id, r.title, r.status, r.reposted_from) for r in v] == [
            (7, "Розробник Python", "saved", None),
            (9, "Repost", "new", 7),
        ]
        assert v[0].tags == ["пайтон"] and v[0].provenance == {"salary": "parsed"}
        assert v[0].description_is_full is True and v[0].notes == "note"
        assert v[0].status_changed_at.isoformat() == "2026-12-01T10:00:00.123456"
        s = c.execute(sa.text("SELECT enabled, config FROM sources")).one()
        assert s == (False, {"category": "Front End"})
        # A new row continues after the imported ids; an empty table still starts at 1.
        new_id = c.scalar(
            sa.text(
                "INSERT INTO filter_profiles (name, profile, notify, is_active) "
                "VALUES ('n', '{}', false, false) RETURNING id"
            )
        )
        assert new_id == 3
        run = "INSERT INTO scrape_runs (source_id, started_at, found_count, new_count) "
        assert c.scalar(sa.text(run + "VALUES (3, now(), 0, 0) RETURNING id")) == 1


def test_refuses_a_used_target_unless_forced(engine: sa.Engine, old: Path) -> None:
    with engine.begin() as c:
        c.execute(
            sa.text(
                "INSERT INTO sources (kind, name, enabled, config) "
                "VALUES ('dou', 'seeded', true, '{}')"
            )
        )
    with pytest.raises(ImportRefused, match=r"not empty \(sources\)"):
        import_sqlite(old, engine)
    import_sqlite(old, engine, force=True)
    with engine.connect() as c:
        assert c.scalars(sa.text("SELECT name FROM sources")).all() == ["dou-frontend"]


def test_a_failed_import_keeps_the_old_rows(
    engine: sa.Engine,
    old: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import_sqlite(old, engine)
    lite = sa.create_engine(f"sqlite:///{old}")
    with lite.begin() as c:
        c.execute(sa.text("UPDATE sources SET kind = :k"), {"k": "x" * 60})  # over the PG limit
    lite.dispose()
    monkeypatch.setattr(cli.app_db, "engine", engine)
    assert cli.main(["import-sqlite", str(old), "--force"]) == 1
    err = capsys.readouterr().err
    assert "failed, nothing imported: value too long" in err and "xxx" not in err
    with engine.connect() as c:
        assert c.scalar(sa.text("SELECT count(*) FROM vacancies")) == 2


def test_cli_reports_counts_and_refusals(
    engine: sa.Engine,
    old: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli.app_db, "engine", engine)
    assert cli.main(["import-sqlite", str(old.parent / "nope.db")]) == 1
    assert "no such file" in capsys.readouterr().err
    assert cli.main(["import-sqlite", str(old)]) == 0
    assert "vacancies: 2 in SQLite, 2 in Postgres" in capsys.readouterr().out
    lite = sa.create_engine(f"sqlite:///{old}")
    with lite.begin() as c:
        c.execute(sa.text("UPDATE alembic_version SET version_num = 'other'"))
    assert cli.main(["import-sqlite", str(old)]) == 1
    assert "run `uv run alembic upgrade other`" in capsys.readouterr().err
    with lite.begin() as c:
        c.execute(sa.text("DELETE FROM alembic_version"))
    assert cli.main(["import-sqlite", str(old)]) == 1
    assert "not a Job Watcher database" in capsys.readouterr().err
    lite.dispose()
