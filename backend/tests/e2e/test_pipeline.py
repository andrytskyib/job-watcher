"""Fixtures -> full pipeline -> stored, deduped, filtered. The spec for app/pipeline.py."""

import asyncio
from typing import Any

import pytest
from sqlalchemy import func, select

from app.models import Vacancy
from app.pipeline import run_once
from app.sources_config import load_sources
from tests.scrapers.golden import FIXTURES

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.xfail(raises=NotImplementedError, reason="pipeline not implemented yet"),
]


class FixtureFetcher:
    """Serves each source's fixture by base_url; `broken` simulates a source that fails."""

    def __init__(self, broken: set[str] = frozenset()) -> None:  # type: ignore[assignment]
        cfg = load_sources()
        self.by_url = {s.base_url: s for s in cfg.sources if s.fixture}
        self.broken = broken

    async def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        src = self.by_url[url]
        if src.name in self.broken:
            raise RuntimeError("layout changed")
        return (FIXTURES / src.fixture).read_text("utf-8")  # type: ignore[operator]


def run(db, **kw):
    return asyncio.run(run_once(db, load_sources(), FixtureFetcher(**kw)))


def test_stores_every_parsed_vacancy(db):
    summary = run(db)
    assert summary.per_source == {"dou-frontend": (12, 12), "djinni-javascript": (11, 11)}
    assert db.scalar(select(func.count()).select_from(Vacancy)) == 23
    assert summary.visible + summary.hidden == 23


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


@pytest.mark.skip(reason="needs Vacancy.closed_at / missed_runs (schema change pending approval)")
def test_vacancy_missing_two_runs_is_closed(db): ...


@pytest.mark.skip(reason="needs repost tracking columns (schema change pending approval)")
def test_repost_keeps_original_first_seen(db): ...
