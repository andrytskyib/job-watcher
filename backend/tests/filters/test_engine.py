"""Engine branches the golden table doesn't reach. Semantics: docs/FILTERS.md."""

import time
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.filters.engine import _CITY_ALIASES, _OBLASTS, _city_countries, evaluate
from app.filters.enrich import regions_in
from app.filters.profile import Decision, FilterProfile, FilterResult, WorkFormatPrefs
from app.scrapers.base import VacancyDTO
from app.scrapers.dou import _CITIES, _COUNTRIES

NOW = datetime(2026, 12, 12, 12, 0)
RATES = {"USD": 1.0, "EUR": 1.1, "UAH": 0.024}


def run(profile: dict[str, Any], **vacancy: Any) -> Decision:
    base: dict[str, Any] = {
        "source": "dou",
        "external_id": "1",
        "url": "u",
        "title": "Frontend Developer",
        "description_is_full": True,
        "published_at": datetime(2026, 12, 11, 12, 0),
    }
    v = VacancyDTO.model_validate(base | vacancy)
    profile = {"miltech_mode": "show"} | profile  # on by default: off here, one filter at a time
    return evaluate(FilterProfile.model_validate(profile), v, rates=RATES, now=NOW)


def only(d: Decision) -> FilterResult:
    assert len(d.results) == 1, d.results
    return d.results[0]


def test_nothing_configured_records_nothing() -> None:
    d = run({})
    assert d.visible and d.results == [] and 55 <= d.score <= 60


@pytest.mark.parametrize(
    ("prefs", "vacancy", "verdict", "reason"),
    [
        ({"remote_ok": False}, {"work_format": "remote"}, "MISMATCH", "not accepted"),
        ({}, {"work_format": "remote", "location": "USA"}, "MATCH", "my country not set"),
        (
            {"my_countries": ["Atlantis"]},
            {"work_format": "remote", "location": "USA"},
            "UNKNOWN",
            "can't place Atlantis",
        ),
        (
            {"my_locations": ["Lisbon"]},
            {"work_format": "office", "location": "Lisbon, Portugal"},
            "MATCH",
            "office in Lisbon",
        ),
    ],
)
def test_work_format_branches(
    prefs: dict[str, Any], vacancy: dict[str, Any], verdict: str, reason: str
) -> None:
    r = only(run({"work_format": prefs}, **vacancy))
    assert r.verdict == verdict and reason in r.reason


def test_company_whitelist_only() -> None:
    r = only(run({"company_whitelist": ["Grammarly"]}, company="Acme"))
    assert (r.verdict, r.hard) == ("MISMATCH", False)  # soft: no boost, no drop
    r = only(run({"company_blacklist": ["EPAM"]}, company="Acme LLC"))
    assert (r.verdict, r.hard) == ("MATCH", True)


def test_age_without_date_and_aware_date() -> None:
    r = only(run({"max_age_days": 7}, published_at=None))
    assert r.verdict == "MATCH" and "unknown" in r.reason
    aware = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    assert only(run({"max_age_days": 7}, published_at=aware)).verdict == "MISMATCH"


def test_future_date_gives_no_freshness_bonus() -> None:
    assert run({}, published_at=datetime(2027, 1, 1)).score == 50  # date unknown: no bonus
    assert run({}, published_at=datetime(2026, 12, 12, 20, 0)).score == 60  # clock skew: age 0


@pytest.mark.parametrize(
    "extreme",
    ["0001-01-01T00:00:00+14:00", "9999-12-31T23:00:00-14:00"],
)
@pytest.mark.parametrize("field", ["published_at", "first_seen_at"])
def test_extreme_aware_dates_are_unknown(extreme: str, field: str) -> None:
    when = datetime.fromisoformat(extreme)
    v = VacancyDTO(source="dou", external_id="1", url="u", title="Dev")
    if field == "published_at":
        v = v.model_copy(update={"published_at": when})
        d = evaluate(FilterProfile(max_age_days=7), v, rates=RATES, now=NOW)
    else:
        d = evaluate(FilterProfile(max_age_days=7), v, rates=RATES, now=NOW, first_seen_at=when)
    assert d.visible and "unknown" in d.results[0].reason


def test_aware_now_is_normalised() -> None:
    aware_now = datetime(2026, 12, 12, 14, 0, tzinfo=ZoneInfo("Europe/Kyiv"))  # 12:00 UTC
    v = VacancyDTO(
        source="dou", external_id="1", url="u", title="Dev", published_at=datetime(2026, 12, 5, 13)
    )
    d = evaluate(FilterProfile(max_age_days=7), v, rates=RATES, now=aware_now)
    assert d.visible  # 6.96 days, not a TypeError or a 2-hour shift


@pytest.mark.parametrize(
    ("text", "verdict"),
    [
        ("Working hours 10:00-19:00 CET.", "MATCH"),
        ("Core hours 9-5pm EST.", "MISMATCH"),  # 9–17 EST = 16–24 Kyiv: 2 h
        ("Work 16-1 UTC+2.", "MISMATCH"),  # 24 h clock, wraps midnight: 16–18 overlap, 2 h
        ("Core hours 1-5pm CET.", "MISMATCH"),  # 13–17 CET = 14–18 Kyiv: 4 h
        ("Core hours 8-5pm CET.", "MATCH"),  # 8am–5pm CET = 9–18 Kyiv: 9 h
        ("Hours 30-40 CET.", "MATCH"),  # 30-40 isn't a time, and CET has no cue of its own
        ("Our clients are in PST.", "MATCH"),  # no working-time cue
        ("We support clients in the EST time zone.", "MATCH"),  # where clients are
        ("Our clients are from the US (EST time zone).", "MATCH"),  # their zone
        ("You won't need to overlap with PST.", "MATCH"),  # negated cue
        ("Hours 9am-5pm PST are not required.", "MISMATCH"),  # negation after: still a window
        ("No 9am-5pm PST hours.", "MATCH"),  # negated hours
        ("You work with the EST or CET time zone.", "MATCH"),  # best window decides
        ("Shift: 9am-6pm GMT-3.", "MISMATCH"),  # 12–21 UTC = 14–23 Kyiv: 4 h
    ],
)
def test_timezone_windows(text: str, verdict: str) -> None:
    tz = {"tz": "Europe/Kyiv", "work_hours": [9, 18], "min_overlap_hours": 5}
    assert only(run({"timezone": tz}, description=text)).verdict == verdict


def test_timezone_bad_profile_zone_is_unknown() -> None:
    r = only(run({"timezone": {"tz": "Mars/Base"}}, description="Work 9-18 CET."))
    assert r.verdict == "UNKNOWN" and "Mars/Base" in r.reason


def test_agency_from_text_and_soft_penalty() -> None:
    d = run({"agency_mode": "penalize"}, description="We hire on behalf of our client.")
    assert only(d).verdict == "MISMATCH" and d.visible
    assert d.score == run({}).score - 10
    d = run({"agency_mode": "hide"}, company="HR Tech Solutions")
    assert only(d).verdict == "MATCH"  # "HR" not as the last word


@pytest.mark.parametrize(
    ("domains", "vacancy", "verdict"),
    [
        (["fintech"], {"industry": "Fintech"}, "MISMATCH"),  # unknown domain: bare name
        (["fintech"], {"description": "A fintech product."}, "MISMATCH"),
        (["defense"], {"description": "We support the military and donate."}, "MATCH"),
        (["defense"], {"industry": "defense"}, "MISMATCH"),
        (["crypto"], {"description": "A crypto exchange."}, "MISMATCH"),
        (["defense"], {"title": "Розробник, служба у ЗСУ"}, "MISMATCH"),
        (["defense"], {"title": "Розробник (донатимо на ЗСУ)"}, "MATCH"),
        (["defense"], {"description": "Ми підтримуємо 3 окрему штурмову бригаду."}, "MATCH"),
        (["adult"], {"description": "Adult education platform."}, "MATCH"),
    ],
)
def test_domain_branches(domains: list[str], vacancy: dict[str, Any], verdict: str) -> None:
    assert only(run({"excluded_domains": domains}, **vacancy)).verdict == verdict


@pytest.mark.parametrize(
    ("text", "verdict"),
    [
        ("Relocation to Warsaw is mandatory.", "MISMATCH"),
        ("Relocation support is available, you must have a visa.", "MATCH"),
        ("We must ship fast.", "MATCH"),
    ],
)
def test_relocation_needs_a_clear_requirement(text: str, verdict: str) -> None:
    assert only(run({"accept_relocation": False}, description=text)).verdict == verdict


def test_salary_reasons_and_bonus() -> None:
    low = only(run({"salary": {"min": 3000}}, salary_min=100000, salary_currency="UAH"))
    assert low.verdict == "MISMATCH" and "2400 USD/month < min 3000" in low.reason
    base = run({}).score
    assert run({"salary": {"min": 3000}}, salary_min=3500, salary_currency="USD").score == (
        base + 10
    )
    up_to = run({"salary": {"min": 3000}}, salary_max=3500, salary_currency="USD")
    assert up_to.score == base  # no lower bound: no bonus
    yearly = run(
        {"salary": {"min": 36000, "period": "year"}}, salary_min=3000, salary_currency="USD"
    )
    assert only(yearly).verdict == "MATCH"


def test_hidden_scores_zero_and_scores_clamp() -> None:
    assert run({"exclude_keywords": ["Frontend"]}).score == 0
    nice = ["a", "b", "c", "d"]
    profile = {"must_have": {"keywords": nice}, "nice_to_have": nice, "company_whitelist": ["Acme"]}
    d = run(profile, description="a b c d", company="Acme")
    assert d.score == 100  # 50 + 24 + 15 + 10 + ~9 freshness, clamped


def test_must_have_all_mode_snippet_is_unknown() -> None:
    r = only(
        run(
            {"must_have": {"keywords": ["Angular", "TypeScript"], "mode": "all"}},
            description="Angular",
            description_is_full=False,
        )
    )
    assert r.verdict == "UNKNOWN" and "TypeScript" in r.reason


def test_agency_product_named_recruitee_is_not_an_agency() -> None:
    r = only(run({"agency_mode": "hide"}, company="Recruitee"))
    assert r.verdict == "MATCH"
    r = only(run({"agency_mode": "hide"}, company="Acme Recruiting"))
    assert r.verdict == "MISMATCH"


@pytest.mark.parametrize("rate", [0.0, -1.0, float("nan"), float("inf")])
def test_unusable_rate_is_unknown(rate: float) -> None:
    v = VacancyDTO(source="dou", external_id="1", url="u", title="Dev", salary_min=3500)
    v = v.model_copy(update={"salary_currency": "XXX"})
    d = evaluate(
        FilterProfile.model_validate({"salary": {"min": 3000}, "miltech_mode": "show"}),
        v,
        rates={"USD": 1.0, "XXX": rate},
        now=NOW,
    )
    assert only(d).verdict == "UNKNOWN" and "can't convert" in only(d).reason


def test_implausible_explicit_numbers_are_unknown() -> None:
    r = only(run({"salary": {"min": 3000}}, salary_min=10**400, salary_currency="USD"))
    assert r.verdict == "UNKNOWN"
    r = only(run({"seniority": ["junior"]}, experience_years=float("nan")))
    assert r.verdict == "UNKNOWN"


@pytest.mark.parametrize("tz", ["../../etc/passwd", "Not/AZone", "/abs"])
def test_invalid_or_traversal_tz_is_unknown(tz: str) -> None:
    r = only(run({"timezone": {"tz": tz}}, description="Work 9-18 CET."))
    assert r.verdict == "UNKNOWN"


@pytest.mark.parametrize("fmt", ["remote", "office"])
def test_a_cut_location_never_hides(fmt: str) -> None:
    # VacancyDTO cuts the list before it gets to Ukraine.
    where = "Germany, " * 40 + "Ukraine"
    d = run({"work_format": {"my_countries": ["Ukraine"]}}, work_format=fmt, location=where)
    assert only(d).verdict == "UNKNOWN"


def test_a_hostile_list_of_places_is_bounded() -> None:
    items = ",".join(f"аб{i}" for i in range(140))
    text = "".join(f"you based in US or {n}{items}. " for n in range(60))
    start = time.perf_counter()
    d = run({"work_format": {"my_countries": ["Ukraine"]}}, work_format="remote", description=text)
    assert time.perf_counter() - start < 0.5
    assert only(d).verdict == "UNKNOWN"


def test_country_only_location() -> None:
    prefs = {"work_format": {"office_ok": True, "my_locations": ["Kyiv"]}}
    assert only(run(prefs, work_format="office", location="Україна")).verdict == "UNKNOWN"
    assert only(run(prefs, work_format="office", location="Poland")).verdict == "MISMATCH"
    assert only(run(prefs, work_format="office", location="Lviv, Ukraine")).verdict == "MISMATCH"


@pytest.mark.parametrize(
    ("selected", "category", "verdict"),
    [
        (["frontend"], "Інше", "UNKNOWN"),
        (["frontend"], "Back End", "MISMATCH"),  # disjoint
        (["backend"], "Front End", "MISMATCH"),
        (["frontend"], "QA / Python", "MISMATCH"),
        (["frontend"], "TypeScript", "UNKNOWN"),  # overlaps
        (["javascript"], "Front End", "UNKNOWN"),  # the reverse
        (["frontend", "backend"], "Fullstack", "UNKNOWN"),
    ],
)
def test_category_parts(selected: list[str], category: str, verdict: str) -> None:
    profile = {"categories": selected}
    d = run(profile, title="Software Engineer", category=category, description="Tools.")
    assert only(d).verdict == verdict


def test_reasons_clip_untrusted_text() -> None:
    # model_copy skips VacancyDTO's own caps: older DB rows and profile entries can be longer.
    long = "X" * 5000
    v = VacancyDTO(source="dou", external_id="1", url="u", title="T").model_copy(
        update={"company": long}
    )
    profile = FilterProfile(company_blacklist=[long], miltech_mode="show")
    r = only(evaluate(profile, v, rates=RATES, now=NOW))
    assert r.verdict == "MISMATCH" and len(r.reason) < 400


def test_miltech_is_the_only_filter_on_by_default() -> None:
    v = VacancyDTO(source="dou", external_id="1", url="u", title="Dev", company="Азов, НГУ")
    r = only(evaluate(FilterProfile(), v, rates=RATES, now=NOW))
    assert (r.filter, r.verdict, r.hard) == ("miltech", "MISMATCH", True)


def test_blank_domain_entry_is_ignored() -> None:
    assert only(run({"excluded_domains": [" * "]}, industry="anything")).verdict == "MATCH"


def test_long_input_is_fast() -> None:
    text = ("9-5 Salary $1 relocation required no " + " " * 1000 + "x") * 200
    profile = {
        "categories": ["frontend"],
        "must_have": {"keywords": ["Angular"]},
        "work_format": {"my_locations": ["Kyiv"]},
        "seniority": ["senior"],
        "salary": {"min": 3000},
        "exclude_keywords": ["php"],
        "english_level": "B2",
        "accept_relocation": False,
        "timezone": {"tz": "Europe/Kyiv"},
        "agency_mode": "hide",
        "excluded_domains": ["gambling", "fintech", "defense"],
    }
    start = time.perf_counter()
    run(profile, title=text, description=text, company=text, location=text, category=text)
    assert time.perf_counter() - start < 2


def test_unusable_years_are_unknown() -> None:
    from app.filters.engine import _V, _seniority

    v = _V(VacancyDTO(source="dou", external_id="1", url="u", title="Dev"), NOW, RATES)
    v.e.min_years = -1.0  # enrich never yields this; the lookup must still be safe
    r = _seniority(FilterProfile(seniority=["junior"]), v)
    assert r is not None and r.verdict == "UNKNOWN"


@pytest.mark.parametrize(
    ("location", "verdict"),
    [
        ("Київська область", "UNKNOWN"),  # my city's oblast
        ("Europe", "UNKNOWN"),  # my country's region
        ("Львівська область", "MISMATCH"),  # another city's oblast
        ("Germany", "MISMATCH"),
    ],
)
def test_city_not_stated(location: str, verdict: str) -> None:
    prefs = {"work_format": {"office_ok": True, "my_locations": ["Kyiv"]}}
    assert only(run(prefs, work_format="office", location=location)).verdict == verdict


@pytest.mark.parametrize(
    ("text", "verdict"),
    [
        ("We can't accept gambling projects.", "MATCH"),
        ("We won’t do betting.", "MATCH"),
        ("We do gambling.", "MISMATCH"),
    ],
)
def test_contractions_negate(text: str, verdict: str) -> None:
    assert only(run({"excluded_domains": ["gambling"]}, description=text)).verdict == verdict


def test_many_zones_in_one_sentence_is_fast() -> None:
    text = "hours UTC " * 5000  # 50k chars, one sentence, 5000 zone cues
    start = time.perf_counter()
    run({"timezone": {"tz": "Europe/Kyiv"}}, description=text, title=text)
    assert time.perf_counter() - start < 0.5


def test_first_seen_at_stands_in_for_published_at() -> None:
    profile = FilterProfile(max_age_days=7)
    v = VacancyDTO(source="dou", external_id="1", url="u", title="Dev")
    seen = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)  # aware: converted to naive UTC
    d = evaluate(profile, v, rates=RATES, now=NOW, first_seen_at=seen)
    assert not d.visible and "10 days old" in d.results[0].reason
    fresh = evaluate(FilterProfile(), v, rates=RATES, now=NOW, first_seen_at=NOW)
    assert fresh.score == 60  # freshness counts from first_seen_at too


@pytest.mark.parametrize(
    ("saved", "countries"),
    [
        ({"my_country": "Ukraine"}, ["Ukraine"]),
        ({"my_country": None}, []),
        ({"my_country": ""}, []),
        ({}, []),
        ({"my_country": "Ukraine", "my_countries": ["Romania"]}, ["Romania"]),  # the new name wins
    ],
)
def test_saved_my_country_is_read_as_a_list(saved: dict[str, Any], countries: list[str]) -> None:
    prefs = WorkFormatPrefs.model_validate(saved)
    assert prefs == WorkFormatPrefs(my_countries=countries)
    assert "my_country" not in prefs.model_dump()


@pytest.mark.parametrize(
    ("countries", "fmt", "location", "verdict"),
    [
        (["Europe"], "remote", "Poland", "MATCH"),  # a region selects its countries
        (["Europe"], "office", "Berlin", "MATCH"),
        (["Europe"], "office", "US", "MISMATCH"),
        (["Worldwide"], "office", "Berlin", "MATCH"),
        (["Romania", "Atlantis"], "remote", "US", "UNKNOWN"),  # Atlantis might be there
        (["Romania", "Atlantis"], "office", "Berlin", "UNKNOWN"),
        (["Romania", "Atlantis"], "office", "Cluj", "MATCH"),
        (["România"], "office", "Cluj", "MATCH"),
        (["Romania"], "office", "San Francisco, CA", "MISMATCH"),  # a code is not a place name
        (["Romania"], "office", "Worldwide", "UNKNOWN"),
        (["Romania"], "office", "за кордоном", "UNKNOWN"),
        (["Romania"], "remote", "Eastern Europe", "MATCH"),
        (["Romania"], "remote", "Nordics", "MISMATCH"),
    ],
)
def test_my_countries(countries: list[str], fmt: str, location: str, verdict: str) -> None:
    prefs = {"work_format": {"my_countries": countries}}
    assert only(run(prefs, work_format=fmt, location=location)).verdict == verdict


def test_place_tables_are_consistent() -> None:
    for country, names in _CITY_ALIASES:
        assert regions_in(country) == [country]
        for name in names:
            assert _city_countries(name.rstrip("*")) == {country}, name
    assert set(_OBLASTS) <= {names[0] for _, names in _CITY_ALIASES}
    # Everything DOU states must be recognised, or a job in Ukraine could look like one abroad.
    assert {c for c in _CITIES if _city_countries(c) != {"Ukraine"}} == {"за кордоном"}
    assert [c for c in _COUNTRIES if len(regions_in(c)) != 1] == []
