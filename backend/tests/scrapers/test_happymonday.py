import asyncio
import json

import pytest

from app.scrapers.happymonday import MAX_PAGES, HappyMondayScraper
from tests.scrapers.golden import assert_matches_golden

BASE = "https://happymonday.ua/jobs-feed.json"
PARAMS = {"category": "fullstack-developer", "per_page": 2}


def _job(i: int, **fields: object) -> dict[str, object]:
    return {"id": i, "url": f"https://happymonday.ua/jobs/{i}", "title": "Dev"} | fields


def _feed(*jobs: object, total: object = None) -> str:
    meta = {"page": 1, "per_page": 2, "total": len(jobs) if total is None else total}
    return json.dumps({"success": True, "data": list(jobs), "meta": meta})


def _parse(raw: str, params: dict | None = None):
    return HappyMondayScraper(None).parse(raw, params or {})


@pytest.mark.parametrize("name", ["frontend", "fullstack"])
def test_parses_feed_fixture(name):
    params = {"category": f"{name}-developer", "per_page": 100}
    assert_matches_golden(HappyMondayScraper, f"happymonday/{name}/feed.json", params)


def test_minimal_job_leaves_unknowns_none():
    (v,) = _parse(_feed(_job(1)))
    stated = {"source": "happymonday", "external_id": "1", "title": "Dev"}
    stated |= {"url": "https://happymonday.ua/jobs/1"}
    assert v.model_dump(exclude_defaults=True) == stated


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"job_format": ["office"]}, {"work_format": "office"}),
        ({"job_format": ["remote", "office"]}, {"work_format": None}),
        ({"job_format": ["remote", 5]}, {"work_format": None}),
        ({"job_format": ["elsewhere"]}, {"work_format": None}),
        ({"job_type": ["full-time", "part-time"]}, {"employment_type": "full-time, part-time"}),
        ({"job_level": ["middle", "senior"]}, {"seniority": "middle, senior"}),
        ({"job_level": ["senior"], "title": "Principal Dev"}, {"seniority": "senior, Principal"}),
        (
            {"job_level": ["middle", "senior"], "title": "Dev / Team Lead"},
            {"seniority": "middle, senior, Lead"},
        ),
        ({"job_level": ["senior"], "title": "Leading Dev"}, {"seniority": "senior"}),
        ({"job_level": ["middle"], "title": "Lead Dev"}, {"seniority": "middle"}),
        ({"categories": [{"name": "x" * 200}] * 60}, {"tags": ["x" * 100] * 50}),
        ({"english_level": ["upper"]}, {"english_level": "B2"}),
        ({"english_level": ["advanced"]}, {"english_level": "C1"}),
        ({"english_level": ["not-important"]}, {"english_level": "none"}),
        ({"english_level": ["upper", "advanced"]}, {"english_level": None}),
        ({"cities": [{"name": "Kyiv"}, {"name": 1}, "x"]}, {"location": "Kyiv"}),
        ({"company": {"name": "A &amp; B"}}, {"company": "A & B"}),
        ({"title": "C &amp; D"}, {"title": "C & D"}),
        ({"is_anonymous": True, "company": None}, {"company": ""}),
        ({"is_anonymous": True, "company": {"name": "Leaked"}}, {"company": ""}),
        ({"published_at": "2026-07-01T10:00:00+03:00"}, {"published_at": "2026-07-01T07:00:00"}),
    ],
)  # fmt: skip
def test_field_mapping(fields, expected):
    (v,) = _parse(_feed(_job(1, **fields)))
    assert v.model_dump(mode="json", include=set(expected)) == expected


@pytest.mark.parametrize(
    ("salary", "expected"),
    [
        (
            {"type": "monthly", "currency": "usd", "min": "2000", "max": "3000"},
            (2000, 3000, "USD", "month"),
        ),
        ({"type": "monthly", "currency": "uah", "min": None, "max": 5}, (None, 5, "UAH", "month")),
        ({"type": "monthly", "currency": 1, "min": "x", "max": "٣"}, (None,) * 4),
        # A period we don't know would be read as "month" by the filter: no salary at all.
        ({"type": "hourly", "currency": "usd", "min": "20", "max": "30"}, (None,) * 4),
        ({"type": "monthly", "currency": "x" * 99, "min": 1, "max": 2}, (1, 2, None, "month")),
        ("2000", (None,) * 4),
    ],
)
def test_salary(salary, expected):
    (v,) = _parse(_feed(_job(1, salary=salary)))
    assert (v.salary_min, v.salary_max, v.salary_currency, v.salary_period) == expected


def test_an_unfilled_template_is_not_a_full_description():
    # must-have may only hide a job when the text is really there.
    empty = "<div><strong>Requirements</strong><br><strong>Nice to have</strong></div>"
    a, b = _parse(_feed(_job(1, description=empty), _job(2, description=f"<p>{'word ' * 60}</p>")))
    assert (a.description, a.description_is_full) == ("Requirements\nNice to have", False)
    assert b.description_is_full
    (cut,) = _parse(_feed(_job(1, description="word " * 20_000)))
    assert not cut.description_is_full


@pytest.mark.parametrize(
    "url",
    [
        None,
        7,
        "http://happymonday.ua/jobs/1",
        "https://evil.example/jobs/1",
        "https://happymonday.ua.evil.example/jobs/1",
        "javascript:alert(1)//happymonday.ua/jobs/1",
        "https://happymonday.ua/jobs/x",
        "https://happymonday.ua/x/jobs/1",
        "https://[happymonday.ua/jobs/1",
        "https://happymonday.ua/jobs/\u0661",  # Arabic-Indic digit
    ],
)
def test_skips_jobs_that_are_not_happymonday_links(url):
    got = _parse(_feed(_job(1, url=url), "not a job", _job(2, url=_job(2)["url"] + "/?ref=x#y")))
    assert [(v.external_id, v.url) for v in got] == [("2", "https://happymonday.ua/jobs/2")]


def test_odd_fields_cost_the_field_not_the_job():
    odd = dict.fromkeys(
        ["title", "company", "cities", "categories", "job_format", "job_type", "job_level"]
        + ["english_level", "salary", "description", "published_at", "is_anonymous"],
        5,
    )
    (v,) = _parse(_feed(_job(1, **odd)))
    assert v.model_dump(exclude_defaults=True).keys() == {"source", "external_id", "url", "title"}
    assert v.title == ""


@pytest.mark.parametrize(
    "raw",
    [
        "<html>maintenance</html>",
        "[]",
        '{"success": false, "data": [], "meta": {"total": 0}}',
        '{"success": true, "data": {}, "meta": {"total": 0}}',
        '{"success": true, "data": [], "meta": []}',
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
    got = asyncio.run(HappyMondayScraper(f).fetch(BASE, PARAMS))
    return [v.external_id for v in got], f.asked


def test_reads_pages_until_the_total():
    # Page 2 repeats a job; the skipped one (bad url) still counts towards the total.
    pages = [
        _feed(_job(1), _job(2, url="x"), total=4),
        _feed(_job(1), _job(3), total=4),
        _feed(_job(4), total=4),
    ]
    assert _fetch(*pages) == (["1", "3", "4"], [PARAMS, PARAMS | {"page": 2}, PARAMS | {"page": 3}])


def test_an_empty_category_is_one_request():
    assert _fetch(_feed()) == ([], [PARAMS])


@pytest.mark.parametrize(
    "pages",
    [
        (_feed(_job(1), _job(2), total=5), _feed(total=5)),  # ends before its own total
        tuple(_feed(_job(i), total=99) for i in range(1, MAX_PAGES + 2)),  # more than the cap
        (_feed(_job(1), _job(2), total=3), RuntimeError("incomplete: HTTP 500")),
    ],
    ids=["short", "cap", "failed page"],
)
def test_an_incomplete_feed_fails_the_source(pages):
    # A partial list would look complete, and the pipeline would close the jobs not in it.
    with pytest.raises(RuntimeError, match="incomplete"):
        _fetch(*pages)
