import asyncio
import json

import pytest

from app.scrapers.himalayas import MAX_PAGES, HimalayasScraper
from tests.scrapers.golden import assert_matches_golden

BASE = "https://himalayas.app/jobs/api/search"
PARAMS = {"q": "frontend", "country": "RO", "sort": "recent"}
COMPANIES = "https://himalayas.app/companies"


def _job(slug: object, **fields: object) -> dict[str, object]:
    link = f"{COMPANIES}/acme/jobs/{slug}?utm_source=api"
    return {"applicationLink": link, "title": "Dev"} | fields


def _feed(*jobs: object, total: object = None) -> str:
    return json.dumps({"jobs": list(jobs), "totalCount": len(jobs) if total is None else total})


def _parse(raw: str):
    return HimalayasScraper(None).parse(raw, PARAMS)


@pytest.mark.parametrize("country", ["ro", "ua"])
def test_parses_feed_fixture(country):
    assert_matches_golden(HimalayasScraper, f"himalayas/{country}/feed.json", PARAMS)


def test_minimal_job_leaves_unknowns_none():
    (v,) = _parse(_feed(_job("dev")))
    stated = {"source": "himalayas", "external_id": "acme/dev", "title": "Dev"}
    stated |= {"url": f"{COMPANIES}/acme/jobs/dev?utm_source=api", "work_format": "remote"}
    assert v.model_dump(exclude_defaults=True) == stated


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"locationRestrictions": []}, {"location": "Worldwide"}),
        ({"locationRestrictions": None}, {"location": None}),
        ({"locationRestrictions": "Romania"}, {"location": None}),
        # Half a restriction would look like all of it and hide the job.
        ({"locationRestrictions": ["United States", 5]}, {"location": None}),
        ({"locationRestrictions": ["Romania", "Spain"]}, {"location": "Romania, Spain"}),
        ({"companyName": "A &amp; B"}, {"company": "A & B"}),
        ({"seniority": ["Mid-level", "Senior"]}, {"seniority": "Mid-level, Senior"}),
        ({"seniority": ["Senior"], "title": "Principal Dev"}, {"seniority": "Senior, Principal"}),
        ({"seniority": ["Senior"], "title": "Leading Dev"}, {"seniority": "Senior"}),
        ({"seniority": ["Mid-level"], "title": "Lead Dev"}, {"seniority": "Mid-level"}),
        ({"pubDate": 1797207078}, {"published_at": "2026-12-14T00:11:18"}),
        ({"pubDate": 1797207078000}, {"published_at": None}),  # milliseconds
        ({"pubDate": 10**30}, {"published_at": None}),
        ({"pubDate": 0}, {"published_at": None}),
        ({"pubDate": True}, {"published_at": None}),
        ({"pubDate": "1797207078"}, {"published_at": None}),
        ({"expiryDate": 1797207078}, {"expires_at": "2026-12-14T00:11:18"}),
        ({"expiryDate": 0}, {"expires_at": None}),  # a placeholder must not hide the job
        ({"description": "<p>word</p>"}, {"description": "word", "description_is_full": True}),
        ({"description": ""}, {"description_is_full": False}),
        ({"description": "word " * 20_000}, {"description_is_full": False}),
    ],
)
def test_field_mapping(fields, expected):
    (v,) = _parse(_feed(_job("dev", **fields)))
    assert v.model_dump(mode="json", include=set(expected)) == expected


def test_a_long_restriction_fills_the_location_to_its_cap():
    # The filter reads a location of 300 characters as cut: unknown, never "not my country".
    (v,) = _parse(_feed(_job("dev", locationRestrictions=["Albania"] * 100)))
    assert len(v.location or "") == 300


@pytest.mark.parametrize(
    ("lo", "hi", "currency", "period", "expected"),
    [
        (50000, 65000, "GBP", "annual", (50000, 65000, "GBP", "year")),
        (1500, None, "usd", "monthly", (1500, None, "USD", "month")),
        (35, 50, "x" * 99, "hourly", (35, 50, None, "hour")),
        (None, None, "PLN", "annual", (None,) * 4),
        # The filter would read these as monthly: no salary at all.
        (500, 900, "USD", "weekly", (None,) * 4),
        (500, 900, "USD", ["annual"], (None,) * 4),
        ("500", 900.5, "USD", "annual", (None,) * 4),
    ],
)
def test_salary(lo, hi, currency, period, expected):
    pay = {"minSalary": lo, "maxSalary": hi, "currency": currency, "salaryPeriod": period}
    (v,) = _parse(_feed(_job("dev", **pay)))
    assert (v.salary_min, v.salary_max, v.salary_currency, v.salary_period) == expected


@pytest.mark.parametrize(
    "link",
    [
        None,
        7,
        "http://himalayas.app/companies/acme/jobs/dev",
        "https://evil.example/companies/acme/jobs/dev",
        "https://himalayas.app.evil.example/companies/acme/jobs/dev",
        "https://himalayas.app@evil.example/companies/acme/jobs/dev",
        "javascript:alert(1)//himalayas.app/companies/acme/jobs/dev",
        "https://himalayas.app/companies/acme/jobs/dev\n",
        "https://himalayas.app/companies/acme/jobs/dev?x=<script>",
        "https://himalayas.app/companies/../jobs/dev",
        "https://himalayas.app/companies/acme/jobs/" + "d" * 120,  # the id wouldn't fit the DB
        "https://himalayas.app/jobs/dev",
    ],
)
def test_skips_jobs_that_are_not_himalayas_links(link):
    got = _parse(_feed(_job("x", applicationLink=link), "not a job", _job("ok")))
    assert [v.external_id for v in got] == ["acme/ok"]


def test_odd_fields_cost_the_field_not_the_job():
    odd = dict.fromkeys(
        ["title", "companyName", "locationRestrictions", "employmentType", "seniority"]
        + [
            "minSalary",
            "currency",
            "salaryPeriod",
            "categories",
            "description",
            "pubDate",
            "expiryDate",
        ],
        {"x": 5},
    )
    (v,) = _parse(_feed(_job("dev", **odd)))
    stated = {"source", "external_id", "url", "title", "work_format"}
    assert v.model_dump(exclude_defaults=True).keys() == stated
    assert v.title == ""


@pytest.mark.parametrize(
    "raw",
    [
        "<html>maintenance</html>",
        "[]",
        '{"error": "Search is temporarily unavailable"}',
        '{"jobs": {}, "totalCount": 0}',
        '{"jobs": []}',
    ],
)
def test_an_error_page_is_an_error_not_an_empty_feed(raw):
    with pytest.raises(ValueError):
        _parse(raw)


class _Pages:
    def __init__(self, *pages: str | Exception) -> None:
        self.pages, self.asked = pages, []

    async def get_text(self, url, params=None):
        assert url == BASE
        self.asked.append(params)
        page = self.pages[params.get("page", 1) - 1]
        if isinstance(page, Exception):
            raise page
        return page


def _fetch(*pages: str | Exception) -> tuple[list[str], list[dict]]:
    f = _Pages(*pages)
    got = asyncio.run(HimalayasScraper(f).fetch(BASE, PARAMS))
    return [v.external_id for v in got], f.asked


@pytest.mark.parametrize(("total", "pages"), [(0, 1), (20, 1), (21, 2), (999, MAX_PAGES)])
def test_reads_the_newest_pages_only(total, pages):
    # Page i repeats a job of the page before: positions shift while we read.
    feeds = [_feed(_job(i), _job(i + 1), total=total) for i in range(MAX_PAGES + 1)]
    ids, asked = _fetch(*feeds)
    assert ids == [f"acme/{i}" for i in range(pages + 1)]
    assert asked == [PARAMS, *(PARAMS | {"page": p} for p in range(2, pages + 1))]


def test_a_failed_page_fails_the_source():
    with pytest.raises(RuntimeError, match="HTTP 503"):
        _fetch(_feed(_job(1), total=50), RuntimeError("HTTP 503"))
