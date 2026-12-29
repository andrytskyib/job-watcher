import json

import pytest

from app.scrapers.jobicy import JobicyScraper
from tests.scrapers.golden import assert_matches_golden

PARAMS = {"count": 100, "industry": "engineering", "geo": "romania,ukraine"}


def _job(i: int, **fields: object) -> dict[str, object]:
    return {"id": i, "url": f"https://jobicy.com/jobs/{i}-dev", "jobTitle": "Dev"} | fields


def _feed(*jobs: object) -> str:
    return json.dumps({"success": True, "jobs": list(jobs)})


def _parse(raw: str):
    return JobicyScraper(None).parse(raw, PARAMS)


def test_parses_feed_fixture():
    assert_matches_golden(JobicyScraper, "jobicy/feed.json", PARAMS)


def test_minimal_job_leaves_unknowns_none():
    (v,) = _parse(_feed(_job(1)))
    stated = {"source": "jobicy", "external_id": "1", "title": "Dev", "work_format": "remote"}
    stated |= {"url": "https://jobicy.com/jobs/1-dev"}
    assert v.model_dump(exclude_defaults=True) == stated


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"jobGeo": "Bulgaria,  Türkiye"}, {"location": "Bulgaria, Türkiye"}),
        ({"jobGeo": "Anywhere"}, {"location": "Anywhere"}),
        ({"jobGeo": " "}, {"location": None}),
        ({"jobLevel": "Any"}, {"seniority": None}),
        ({"jobLevel": "Midweight, Senior"}, {"seniority": "middle, Senior"}),
        ({"jobLevel": "Senior", "jobTitle": "Lead Dev"}, {"seniority": "Senior, Lead"}),
        ({"jobType": ["Full-Time", "Contract"]}, {"employment_type": "Full-Time, Contract"}),
        ({"jobIndustry": ["QA &amp; Testing", 5]}, {"tags": ["QA & Testing"]}),
        ({"pubDate": "2026-12-28T05:57:43+02:00"}, {"published_at": "2026-12-28T03:57:43"}),
        ({"expiryDate": "2027-01-27T23:59:59+02:00"}, {"expires_at": "2027-01-27T21:59:59"}),
        # A placeholder must not hide the job.
        ({"expiryDate": "1970-01-01T00:00:00+00:00"}, {"expires_at": None}),
        ({"expiryDate": "0001-01-01T00:00:00"}, {"expires_at": None}),
        ({"jobDescription": "<p>a</p>"}, {"description": "a", "description_is_full": True}),
        ({"jobDescription": ""}, {"description_is_full": False}),
        ({"jobDescription": "word " * 20_000}, {"description_is_full": False}),
    ],
)
def test_field_mapping(fields, expected):
    (v,) = _parse(_feed(_job(1, **fields)))
    assert v.model_dump(mode="json", include=set(expected)) == expected


@pytest.mark.parametrize(
    ("salary", "expected"),
    [
        ({"salaryMin": 75000, "salaryPeriod": "yearly"}, (75000, None, "GBP", "year")),
        ({"salaryMin": 20, "salaryMax": 30, "salaryPeriod": "hourly"}, (20, 30, "GBP", "hour")),
        ({"salaryMin": 20, "salaryMax": 30}, (None,) * 4),  # would be read as monthly
        ({"salaryMin": 20, "salaryMax": 30, "salaryPeriod": "weekly"}, (None,) * 4),
    ],
)
def test_salary(salary, expected):
    (v,) = _parse(_feed(_job(1, salaryCurrency="GBP", **salary)))
    assert (v.salary_min, v.salary_max, v.salary_currency, v.salary_period) == expected


@pytest.mark.parametrize(
    "url",
    [
        None,
        7,
        "http://jobicy.com/jobs/1-dev",
        "https://jobicy.com.evil.example/jobs/1-dev",
        "https://jobicy.com@evil.example/jobs/1-dev",
        "javascript:alert(1)//jobicy.com/jobs/1-dev",
        "https://jobicy.com/jobs/dev",
        "https://jobicy.com/jobs/\u0661-dev",  # Arabic-Indic digit
        "https://jobicy.com/jobs/1-dev?x=<script>",
    ],
)
def test_skips_jobs_that_are_not_jobicy_links(url):
    got = _parse(_feed(_job(1, url=url), "not a job", _job(2)))
    assert [v.external_id for v in got] == ["2"]


def test_odd_fields_cost_the_field_not_the_job():
    odd = dict.fromkeys(
        ["jobTitle", "companyName", "jobGeo", "jobType", "jobLevel", "jobIndustry", "salaryMin"]
        + ["salaryCurrency", "salaryPeriod", "jobDescription", "pubDate", "expiryDate"],
        {"x": 5},
    )
    (v,) = _parse(_feed(_job(1, **odd)))
    stated = {"source", "external_id", "url", "title", "work_format"}
    assert v.model_dump(exclude_defaults=True).keys() == stated


@pytest.mark.parametrize(
    "raw",
    [
        "<html>maintenance</html>",
        "[]",
        '{"success": false, "error": "Invalid cursor", "jobs": []}',
        '{"success": true, "jobs": {}}',
    ],
)
def test_an_error_page_is_an_error_not_an_empty_feed(raw):
    with pytest.raises(ValueError):
        _parse(raw)
