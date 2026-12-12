"""Every configured source is wired end to end: scraper class, fixture, golden file."""

import json

import pytest

from app.scrapers.base import VacancyDTO
from app.scrapers.registry import all_scrapers
from app.sources_config import load_sources
from tests.scrapers.golden import FIXTURES, _NoFetch

SOURCES = load_sources().sources
WITH_FIXTURE = [s for s in SOURCES if s.fixture]


def test_source_names_unique():
    names = [s.name for s in SOURCES]
    assert len(names) == len(set(names))


@pytest.mark.parametrize("src", SOURCES, ids=lambda s: s.name)
def test_source_points_to_registered_scraper(src):
    assert src.scraper in all_scrapers(), f"{src.scraper} is not a BaseScraper subclass"


@pytest.mark.parametrize("src", [s for s in SOURCES if s.enabled], ids=lambda s: s.name)
def test_enabled_source_has_fixture_and_golden(src):
    assert src.fixture, "enabled sources need a fixture (docs/SOURCES.md)"
    path = FIXTURES / src.fixture
    assert path.is_file()
    golden = json.loads(path.with_name("expected.json").read_text("utf-8"))
    assert golden, "expected.json must not be empty"
    for row in golden:
        row.pop("description_prefix")
        VacancyDTO.model_validate(row)


_NOT_YET = {"DjinniScraper"}  # TODO(next task): drop each scraper as its parser lands


@pytest.mark.parametrize(
    "src",
    [
        pytest.param(
            s, marks=pytest.mark.xfail(raises=NotImplementedError, reason="parser not implemented")
        )
        if s.scraper in _NOT_YET
        else s
        for s in WITH_FIXTURE
    ],
    ids=lambda s: s.name,
)
def test_parser_returns_valid_dtos(src):
    raw = (FIXTURES / src.fixture).read_text("utf-8")
    got = all_scrapers()[src.scraper](_NoFetch()).parse(raw, src.params)
    assert got and all(isinstance(v, VacancyDTO) for v in got)
    assert all(v.source == all_scrapers()[src.scraper].name for v in got)
