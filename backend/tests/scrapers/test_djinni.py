import asyncio
import json
import time
from datetime import datetime

import pytest

from app.scrapers.djinni import MAX_PAGES, MAX_POSTINGS, PAGE_SIZE, DjinniScraper
from app.scrapers.fields import HTML_TAG, MAX_HTML, html_text
from tests.scrapers.golden import assert_matches_golden

URL = "https://djinni.co/jobs/1-dev/"


def _page(*postings: object, cards: str = "") -> str:
    ld = json.dumps(list(postings))
    return f'<html><script type="application/ld+json">{ld}</script>{cards}</html>'


def _card(*spans: str) -> str:
    meta = "".join(f"<span>\n {s}\n</span>" for s in spans)
    return f'<div id="job-item-1"><div class="fw-medium text-gray-800">{meta}</div></div>'


def _parse(raw: str, params: dict | None = None):
    return DjinniScraper(None).parse(raw, params or {})


def test_parses_listing_fixture():
    assert_matches_golden(DjinniScraper, "djinni/page.html", {"primary_keyword": "JavaScript"})


@pytest.mark.parametrize(
    ("folder", "keyword"),
    [("fullstack", "Fullstack"), ("nodejs", "Node.js"), ("reactjs", "React.js")],
)
def test_parses_other_keyword_fixtures(folder, keyword):
    assert_matches_golden(DjinniScraper, f"djinni/{folder}/page.html", {"primary_keyword": keyword})


def _jobs(first: int, n: int = PAGE_SIZE, category: str | None = "Fullstack") -> str:
    """A page of n postings with ids from `first`; category None = not stated."""
    extra = {"category": category} if category else {}
    return _page(
        *(
            {"@type": "JobPosting", "url": f"https://djinni.co/jobs/{i}-dev/"} | extra
            for i in range(first, first + n)
        )
    )


class _Pages:
    """Page N of the listing is pages[N-1]; an exception is raised; past the end = a test bug."""

    def __init__(self, *pages: str | Exception) -> None:
        self.pages, self.asked = pages, []

    async def get_text(self, url, params=None):
        assert url == "https://djinni.co/jobs/"
        self.asked.append(params)
        page = self.pages[params.get("page", 1) - 1]
        if isinstance(page, Exception):
            raise page
        return page


def _fetch(*pages: str | Exception) -> tuple[list[int], list[dict]]:
    f = _Pages(*pages)
    params = {"primary_keyword": "Fullstack"}
    got = asyncio.run(DjinniScraper(f).fetch("https://djinni.co/jobs/", params))
    assert params == {"primary_keyword": "Fullstack"}
    return [int(v.external_id) for v in got], f.asked


def test_reads_pages_until_one_is_not_full():
    # Page 2 repeats a job: a new posting shifted the list between the two requests.
    ids, asked = _fetch(_jobs(1), _jobs(15), _jobs(30, 3))
    assert ids == list(range(1, 33))
    assert asked == [
        {"primary_keyword": "Fullstack"},
        {"primary_keyword": "Fullstack", "page": 2},
        {"primary_keyword": "Fullstack", "page": 3},
    ]


def test_a_short_first_page_is_the_only_request():
    assert _fetch(_jobs(1, 7)) == (list(range(1, 8)), [{"primary_keyword": "Fullstack"}])


def test_a_skipped_posting_does_not_end_the_listing():
    first = _jobs(1).replace("https://djinni.co/jobs/4-dev/", "https://evil.example/4")
    ids, asked = _fetch(first, _jobs(16, 1))
    assert ids == [i for i in range(1, 17) if i != 4] and len(asked) == 2


def test_page_past_the_end_adds_nothing():
    # Exactly one full page: ?page=2 redirects to /jobs/, 15 jobs of any category.
    ids, asked = _fetch(_jobs(1), _jobs(100, category="QA Automation"))
    assert ids == list(range(1, 16)) and len(asked) == 2


def test_a_repeated_page_ends_the_listing():
    ids, asked = _fetch(_jobs(1), _jobs(1))
    assert ids == list(range(1, 16)) and len(asked) == 2


def test_unknown_keyword_yields_nothing():
    assert _fetch(_jobs(1, category="Other")) == ([], [{"primary_keyword": "Fullstack"}])


def test_category_guard_keeps_unstated_and_other_case():
    raw = _page(
        {"@type": "JobPosting", "url": "https://djinni.co/jobs/1-a/"},
        {"@type": "JobPosting", "url": "https://djinni.co/jobs/2-a/", "category": 5},
        {"@type": "JobPosting", "url": "https://djinni.co/jobs/3-a/", "category": "FullStack"},
        {"@type": "JobPosting", "url": "https://djinni.co/jobs/4-a/", "category": "DevOps"},
    )
    got = _parse(raw, {"primary_keyword": "Fullstack"})
    assert [v.external_id for v in got] == ["1", "2", "3"]


def test_a_listing_past_the_page_cap_fails_the_source():
    with pytest.raises(RuntimeError, match=f"page {MAX_PAGES} is still full"):
        _fetch(*(_jobs(1 + PAGE_SIZE * i) for i in range(MAX_PAGES + 1)))


def test_a_failing_later_page_fails_the_source():
    # A partial list would look complete, and the pipeline would close the jobs not in it.
    with pytest.raises(RuntimeError, match="HTTP 500"):
        _fetch(_jobs(1), RuntimeError("HTTP 500"))


def test_a_later_page_without_job_data_fails_the_source():
    # Not the end of the list (that shows other jobs): a bot check or a changed layout.
    with pytest.raises(RuntimeError, match="page 2 has no job data"):
        _fetch(_jobs(1), "<html>Just a moment...</html>")


def test_unstorable_characters_cost_only_themselves():
    raw = _page({"@type": "JobPosting", "url": URL, "title": "De\0v \ud800", "description": "a\0b"})
    (v,) = _parse(raw)
    assert (v.title, v.description) == ("Dev ?", "ab")


def test_minimal_posting_leaves_unknowns_none():
    (v,) = _parse(_page({"@type": "JobPosting", "url": URL + "?ref=x#y", "title": "Dev"}))
    assert (v.external_id, v.url, v.title, v.company) == ("1", URL, "Dev", "")
    assert v.model_dump(
        include={"work_format", "english_level", "location", "salary_min", "published_at"}
    ) == dict.fromkeys(["work_format", "english_level", "location", "salary_min", "published_at"])
    assert v.category is None and v.experience_years is None and v.employment_type is None


def test_category_falls_back_to_param():
    (v,) = _parse(_page({"@type": "JobPosting", "url": URL}), {"primary_keyword": "JavaScript"})
    assert v.category == "JavaScript"


@pytest.mark.parametrize(
    ("spans", "expected"),
    [
        (["English - None"], {"english_level": "none"}),
        (["Hybrid Remote", "English - C1"], {"work_format": "hybrid", "english_level": "C1"}),
        (["Office Work"], {"work_format": "office"}),
        (["Remote-ish", "SaaS"], {"work_format": None, "english_level": None}),
    ],
)
def test_card_metadata(spans, expected):
    (v,) = _parse(_page({"@type": "JobPosting", "url": URL}, cards=_card(*spans)))
    assert v.model_dump(include=set(expected)) == expected


def test_card_location():
    card = '<div id="job-item-1"><span class="location-text"> Kyiv,\n Lviv </span></div>'
    (v,) = _parse(_page({"@type": "JobPosting", "url": URL}, cards=card))
    assert v.location == "Kyiv, Lviv"


@pytest.mark.parametrize(
    ("amount", "expected"), [(2500.0, 2500), (1.5, None), (-1, None), (10**19, None)]
)
def test_salary_amount_bounds(amount, expected):
    salary = {"value": {"minValue": amount}}
    (v,) = _parse(_page({"@type": "JobPosting", "url": URL, "baseSalary": salary}))
    assert v.salary_min == expected


def test_salary_maps():
    salary = {"currency": "EUR", "value": {"minValue": 10, "maxValue": 20, "unitText": "HOUR"}}
    (v,) = _parse(_page({"@type": "JobPosting", "url": URL, "baseSalary": salary}))
    assert (v.salary_min, v.salary_max, v.salary_currency, v.salary_period) == (
        10,
        20,
        "EUR",
        "hour",
    )


@pytest.mark.parametrize(
    "url",
    [
        None,
        "https://evil.example/jobs/1-x/",
        "http://djinni.co/jobs/1-x/",
        "javascript:alert(1)//djinni.co/jobs/1-x/",
        "https://djinni.co/jobs/",
        "https://djinni.co/jobs/x-1/",
        "https://djinni.co/x/jobs/1-x/",
        "https://djinni.co/jobs/1-/",
        "https://djinni.co/jobs/1-%2e%2e/",
        "https://[djinni.co/jobs/1-x/",
        "https://djinni.co/jobs/\u0661\u0662-x/",  # Arabic-Indic digits
        "https://djinni.co/jobs/1234567890123-x/",
    ],
)
def test_skips_postings_that_are_not_djinni_vacancy_links(url):
    posting = {"@type": "JobPosting", "title": "x"} | ({"url": url} if url else {})
    assert _parse(_page(posting)) == []


@pytest.mark.parametrize(
    "raw",
    [
        "<html></html>",
        '<script type="application/ld+json">{not json</script>',
        '<script type="application/ld+json">"a string"</script>',
        '<script type="application/ld+json">42</script>',
        _page("x", 1, None, {"@type": "Organization", "url": URL}),
        '<script type="application/ld+json">[{"a": ' + "9" * 5000 + "}]</script>",
        # raw text is parsed as HTML, never resolved as a URL or a path
        "file:///etc/hosts",
        "/etc/hosts",
        "https://example.com/",
    ],
)
def test_bad_json_ld_yields_nothing(raw):
    assert _parse(raw) == []


def test_single_dict_script_parses():
    posting = json.dumps({"@type": "JobPosting", "url": URL})
    ld = f'<script type="application/ld+json">{posting}</script>'
    assert [v.external_id for v in _parse(ld)] == ["1"]


@pytest.mark.parametrize(
    "odd",
    [
        {"title": ["no"], "hiringOrganization": {"name": 5}, "industry": {}, "category": 1},
        {"employmentType": ["FULL_TIME", "CONTRACTOR"]},
        {"experienceRequirements": {"monthsOfExperience": "36"}},
        {"experienceRequirements": {"monthsOfExperience": 10**400}},
        {"experienceRequirements": {"monthsOfExperience": True}},
        {
            "baseSalary": {
                "currency": 1,
                "value": {"minValue": "a", "maxValue": 1.5, "unitText": ["MONTH"]},
            }
        },
        {"description": ["x"], "datePosted": "0001-01-01T00:00+05:00"},
    ],
)
def test_odd_field_costs_the_field_not_the_vacancy(odd):
    (v,) = _parse(_page({"@type": "JobPosting", "url": URL} | odd))
    assert v.model_dump(
        include={
            "title",
            "company",
            "employment_type",
            "experience_years",
            "salary_min",
            "salary_max",
            "salary_currency",
            "salary_period",
            "category",
            "industry",
            "description",
            "published_at",
        }
    ) == {"title": "", "company": "", "description": ""} | dict.fromkeys(
        [
            "employment_type",
            "experience_years",
            "salary_min",
            "salary_max",
            "salary_currency",
            "salary_period",
            "category",
            "industry",
            "published_at",
        ]
    )


def test_nan_months_is_unknown():
    raw = _page({"@type": "JobPosting", "url": URL}).replace(
        '"url"', '"experienceRequirements": {"monthsOfExperience": NaN}, "url"'
    )
    (v,) = _parse(raw)
    assert v.experience_years is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("<b>Bold</b> move", "Bold move"),
        ("<ul><li>Python</li><li>Django</li></ul>", "Python Django"),
        ("Use <Generics> and TS &amp; more", "Use <Generics> and TS & more"),
        ("<p>TS &amp; more</p>", "TS & more"),  # entities decode on both paths
        ("if n<a and x>0 ok", "if n<a and x>0 ok"),  # comparisons are not tags
        ("x<b or y>z", "x<b or y>z"),
        ("Hi <svg onload=alert(1)>there", "Hi there"),
        ('<iframe src="https://x.example"></iframe>Ok', "Ok"),
        ("<details open ontoggle=alert(1)>x</details>", "x"),
        # no closing tag, unlisted: stays as text (rendered escaped, see SOURCES.md)
        ("<details ontoggle=alert(1)>x", "<details ontoggle=alert(1)>x"),
        ("Use <T = string> defaults", "Use <T = string> defaults"),
        ("Use <T extends Foo = string> defaults", "Use <T extends Foo = string> defaults"),
        ("Ranges: 1<a and b = 2 ok", "Ranges: 1<a and b = 2 ok"),
        ("if a<b and c=d then x<y", "if a<b and c=d then x<y"),
        ("Use <T extends Foo=string> ok", "Use <T extends Foo=string> ok"),
        ("if n<limit and step=2 then n>0 ok", "if n<limit and step=2 then n>0 ok"),
        ("<textarea>note</textarea>", "note"),
    ],
)
def test_description_is_plain_text(text, expected):
    (v,) = _parse(_page({"@type": "JobPosting", "url": URL, "description": text}))
    assert " ".join(v.description.split()) == expected and v.description_is_full


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Line one\n\n\nLine two\n", "Line one\nLine two"),
        ("<ul><li>Python</li><li>Django</li></ul>", "Python\nDjango"),
        ("<b>Bold</b> move", "Bold move"),  # inline tags never break a line
        ("<b>Bold</b> move and <a href=x>link</a> ok", "Bold move and link ok"),
        ("<p> One <br>two </p><div>three</div>", "One\ntwo\nthree"),
        ("<table><tr><td>Python</td><td>Django</td></tr></table>", "Python\nDjango"),
        ("<dl><dt>Stack</dt><dd>Go</dd></dl>", "Stack\nGo"),
        ("<blockquote>A</blockquote><section>B</section>", "A\nB"),
    ],
)
def test_description_keeps_one_block_per_line(text, expected):
    (v,) = _parse(_page({"@type": "JobPosting", "url": URL, "description": text}))
    assert v.description == expected


@pytest.mark.parametrize(
    "text",
    [
        "<script>alert(1)</script>Hi",
        "<style>p { color: red }</style><noscript>No JS</noscript>Hi",
        "<p>Hi</p><template><p>draft</p></template>",
        "<script async src=x>alert(1)</script>Hi",  # a boolean first attribute still counts
        "&lt;script&gt;alert(1)&lt;/script&gt;Hi",  # entity-encoded markup is stripped too
    ],
)
def test_hidden_elements_lose_their_text(text):
    # Called directly: a raw "</script>" would also end the test page's JSON-LD script.
    assert html_text(text) == "Hi"


def test_a_page_with_far_too_many_postings_is_refused():
    with pytest.raises(ValueError, match="101 postings"):
        _parse(_jobs(1, MAX_POSTINGS + 1))


def test_nested_cards_are_read_in_bounded_time():
    # Every card holds all the later ones, so each search covers the rest of the page.
    cards = "".join(f'<div id="job-item-{i}">' for i in range(1, MAX_POSTINGS + 1))
    raw = _jobs(1, MAX_POSTINGS) + cards + "<br>" * 200_000
    start = time.perf_counter()
    assert len(_parse(raw)) == MAX_POSTINGS
    assert time.perf_counter() - start < 2


def test_a_huge_nested_description_is_cut_and_not_full():
    # Uncut, this input keeps the HTML parser busy for minutes.
    huge = "Hi" + "<div>" * 400_000 + "end"
    raw = _page({"@type": "JobPosting", "url": URL, "description": huge})
    (v,) = _parse(raw)
    assert (v.description, v.description_is_full) == ("Hi", False)
    assert html_text("x" * (MAX_HTML + 1)) == "x" * MAX_HTML


def test_bad_url_does_not_lose_the_page():
    bad = {"@type": "JobPosting", "url": "https://[djinni.co/jobs/2-x/"}
    good = {"@type": "JobPosting", "url": URL}
    assert [v.external_id for v in _parse(_page(bad, good))] == ["1"]


@pytest.mark.parametrize(
    ("posted", "expected"),
    [
        ("yesterday", None),
        (12345, None),
        ("2026-12-11T16:00:45.196332", datetime(2026, 12, 11, 14, 0, 45)),  # Kyiv time
        ("2026-07-11T16:00:45", datetime(2026, 7, 11, 13, 0, 45)),  # summer time
        ("2026-12-11T18:00:45+02:00", datetime(2026, 12, 11, 16, 0, 45)),
        ("0001-01-01T00:00+05:00", None),
    ],
)
def test_published_at(posted, expected):
    (v,) = _parse(_page({"@type": "JobPosting", "url": URL, "datePosted": posted}))
    assert v.published_at == expected


@pytest.mark.parametrize(
    "text",
    [
        "<b " * 100_000,
        "<p" * 200_000,
        "<x " * 100_000,
        "<x a b " * 50_000,
        "<x/a/" * 60_000,
        "<b x=" * 60_000,
        "<a                " * 20_000,
        "<a b c d e f g h i " * 10_000,
    ],
)
def test_markup_check_is_linear(text):
    # Quadratic backtracking took tens of seconds on inputs this size; linear takes milliseconds.
    # 2 s leaves room for a loaded CI runner and still catches quadratic behaviour.
    start = time.perf_counter()
    assert HTML_TAG.search(text) is None
    assert time.perf_counter() - start < 2
