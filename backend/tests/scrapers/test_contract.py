"""Every configured source is wired end to end: scraper class, fixture, golden file."""

import asyncio
import json

import pytest

from app.fetchers import FixtureFetcher
from app.scrapers.base import VacancyDTO
from app.scrapers.fields import job_list
from app.scrapers.registry import all_scrapers
from app.sources_config import CONFIG_PATH, load_sources
from tests.scrapers.golden import FIXTURES, _NoFetch

SOURCES = load_sources(CONFIG_PATH).sources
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


@pytest.mark.parametrize("src", WITH_FIXTURE, ids=lambda s: s.name)
def test_parser_returns_valid_dtos(src):
    raw = (FIXTURES / src.fixture).read_text("utf-8")
    got = all_scrapers()[src.scraper](_NoFetch()).parse(raw, src.params)
    assert got and all(isinstance(v, VacancyDTO) for v in got)
    assert all(v.source == all_scrapers()[src.scraper].name for v in got)


@pytest.mark.parametrize("src", [s for s in SOURCES if s.enabled], ids=lambda s: s.name)
def test_offline_run_needs_only_the_fixture(src):
    # A fixture that looks like a full page would make a paging scraper ask for a second one.
    scraper = all_scrapers()[src.scraper](FixtureFetcher(load_sources(CONFIG_PATH)))
    got = asyncio.run(scraper.fetch(src.base_url, src.params))
    golden = (FIXTURES / src.fixture).with_name("expected.json").read_text("utf-8")
    assert [v.external_id for v in got] == [row["external_id"] for row in json.loads(golden)]


def test_dto_caps_untrusted_text():
    v = VacancyDTO(
        source="x",
        external_id="1",
        url="u",
        title="t" * 999,
        location="l" * 999,
        description="d" * 200_000,
        industry="i" * 999,
        seniority="s" * 999,
        employment_type="e" * 999,
    )
    assert (len(v.title), len(v.location or ""), len(v.description)) == (300, 300, 100_000)
    assert len(v.industry or "") == 100
    assert (len(v.seniority or ""), len(v.employment_type or "")) == (300, 300)


@pytest.mark.parametrize("jobs", [None, {}, [{}] * 201])
def test_a_job_list_of_the_wrong_shape_or_size_is_an_error(jobs):
    with pytest.raises(ValueError):
        job_list(jobs)
    assert job_list([{}] * 200)


def test_cut_description_is_not_full():
    # A keyword past the cut is unknown, not missing: must-have can't MISMATCH on it.
    v = VacancyDTO(
        source="x", external_id="1", url="u", title="t", description="d" * 200_000,
        description_is_full=True,
    )  # fmt: skip
    assert not v.description_is_full
    full = VacancyDTO(source="x", external_id="1", url="u", title="t", description_is_full=True)
    assert full.description_is_full
