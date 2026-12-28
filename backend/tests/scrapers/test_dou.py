import pytest

from app.scrapers.dou import DouScraper
from tests.scrapers.golden import assert_matches_golden

LINK = "https://jobs.dou.ua/companies/acme/vacancies/1/?utm_source=jobsrss"


def _feed(*items: str) -> str:
    return f"<rss><channel>{''.join(items)}</channel></rss>"


def test_parses_rss_fixture():
    assert_matches_golden(DouScraper, "dou/feed.xml", {"category": "Front End"})


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Dev в Acme, $2000", {"salary_min": 2000, "salary_max": 2000}),
        ("Dev в Acme, від $2000", {"salary_min": 2000, "salary_max": None}),
        ("Dev в Acme, до $2000", {"salary_min": None, "salary_max": 2000}),
        ("Dev в Acme, Київ, Невідоме місто", {"company": "Acme, Київ, Невідоме місто"}),
        ("Dev в Foo, Bar (Group), Київ", {"company": "Foo, Bar (Group)", "location": "Київ"}),
        ("Dev в Acme, Варшава (Польща)", {"company": "Acme", "location": "Варшава (Польща)"}),
        ("Dev в Acme, віддалено", {"work_format": "remote", "location": None}),
        ("Dev without company", {"title": "Dev without company", "company": ""}),
    ],
)
def test_title_edge_cases(title, expected):
    (v,) = DouScraper(None).parse(
        _feed(f"<item><title>{title}</title><link>{LINK}</link></item>"), {}
    )
    assert v.model_dump(include=set(expected)) == expected
    assert v.published_at is None and v.category is None


def test_item_without_title_still_parses():
    (v,) = DouScraper(None).parse(_feed(f"<item><link>{LINK}</link></item>"), {})
    assert (v.external_id, v.url, v.title) == (
        "1",
        "https://jobs.dou.ua/companies/acme/vacancies/1/",
        "",
    )


@pytest.mark.parametrize(
    "link",
    [
        "",  # no <link> at all
        "https://dou.ua/x",
        "https://evil.example/companies/a/vacancies/1/",
        "http://jobs.dou.ua/companies/a/vacancies/1/",
        "javascript:alert(1)//jobs.dou.ua/companies/a/vacancies/1/",
        "https://jobs.dou.ua/x/companies/a/vacancies/1/",
        "https://[jobs.dou.ua/companies/a/vacancies/1/",
    ],
)
def test_skips_items_that_are_not_dou_vacancy_links(link):
    item = (
        f"<item><title>x</title><link>{link}</link></item>"
        if link
        else "<item><title>x</title></item>"
    )
    assert DouScraper(None).parse(_feed(item), {}) == []


def test_a_cut_description_is_not_full():
    text = f"<item><link>{LINK}</link><description>{'word ' * 20_000}</description></item>"
    (v,) = DouScraper(None).parse(_feed(text), {})
    assert (len(v.description), v.description_is_full) == (49_999, False)


@pytest.mark.parametrize("raw", ["file:///etc/hosts", "/etc/hosts", "https://example.com/feed"])
def test_raw_text_is_never_resolved_as_a_url_or_path(raw, monkeypatch):
    def no_open(*a, **k):
        raise AssertionError("parser must not open files")

    monkeypatch.setattr("builtins.open", no_open)
    assert DouScraper(None).parse(raw, {}) == []
