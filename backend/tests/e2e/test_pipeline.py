"""Fixtures -> full pipeline -> stored, deduped, filtered. The spec for app/pipeline.py."""

import pytest
from sqlalchemy import func, select

from app.models import Vacancy
from app.sources_config import CONFIG_PATH, load_sources
from tests.pipeline_helpers import run

pytestmark = pytest.mark.e2e


def test_stores_every_parsed_vacancy(db):
    summary = run(db)
    assert summary.per_source == {"dou-frontend": (12, 12), "djinni-javascript": (11, 11)}
    assert db.scalar(select(func.count()).select_from(Vacancy)) == 23
    assert summary.visible + summary.hidden == 23


def test_every_real_source_runs(db):
    cfg = load_sources(CONFIG_PATH)
    summary = run(db, cfg)
    assert summary.errors == {}
    assert set(summary.per_source) == {s.name for s in cfg.sources if s.enabled}
    assert all(found > 0 for found, _ in summary.per_source.values())
    new = sum(n for _, n in summary.per_source.values())
    assert db.scalar(select(func.count()).select_from(Vacancy)) == new


def test_second_run_finds_nothing_new(db):
    run(db)
    assert run(db).per_source == {"dou-frontend": (12, 0), "djinni-javascript": (11, 0)}


def test_same_job_on_dou_and_djinni_is_one_group(db):
    run(db)
    keys = db.scalars(select(Vacancy.source).where(Vacancy.company.like("Agroplace%"))).all()
    groups = db.execute(
        select(Vacancy.dedupe_key, func.count())
        .group_by(Vacancy.dedupe_key)
        .having(func.count(func.distinct(Vacancy.source)) > 1)
    ).all()
    assert len(keys) == 3 and len(groups) == 1


def test_one_failing_source_does_not_stop_others(db):
    summary = run(db, broken={"dou-frontend"})
    assert "layout changed" in summary.errors["dou-frontend"]
    assert summary.per_source["djinni-javascript"] == (11, 11)
