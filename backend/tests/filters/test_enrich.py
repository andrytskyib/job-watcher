"""enrich.py extractors, including branches the golden table doesn't reach."""

import random
import re
import time
from typing import Any

import pytest

from app.filters.enrich import (
    _PROVENANCE_KEYS,
    _REGIONS,
    REGION_PARENTS,
    _restriction,
    _text_salary,
    clean_text,
    enrich,
    has_token,
    regions_in,
)
from app.scrapers.base import VacancyDTO


def vac(**kw: Any) -> VacancyDTO:
    base: dict[str, Any] = {"source": "dou", "external_id": "1", "url": "u", "title": "Developer"}
    return VacancyDTO.model_validate(base | kw)


@pytest.mark.parametrize(
    ("text", "keyword", "hit"),
    [
        ("Angular17, NgRx", "Angular", True),
        ("Angular 2+ required", "angular", True),
        ("We use Angular.", "Angular", True),
        ("Only NgRx here", "Angular", True),
        ("legacy AngularJS app", "Angular", False),
        ("legacy Angular.js app", "Angular", False),
        ("legacy Angular JS app", "Angular", False),
        ("Strong JS skills", "JavaScript", True),
        ("Node.js backend", "JavaScript", True),
        ("Java 21, Spring", "JavaScript", False),
        ("JavaScript only", "Java", False),
        ("TS everywhere", "TypeScript", True),
        ("TypeScript everywhere", "ts", True),
        ("C++ and C#", "C++", True),
        ("React  Native apps", "React Native", True),
        ("оборонних технологій", "оборонн*", True),
        ("оборонних технологій", "оборонн", False),
        ("anything", "  ", False),
        ("anything", "*", False),  # an empty stem matches nothing
        ("legacy Angular 1.x app", "Angular", False),  # Angular means 2+
        ("legacy Angular 1.5 app", "Angular", False),
        ("Angular 1+ years of experience", "Angular", True),
        ("Angular 1", "Angular", True),  # unclear: prefer a false keep
        ("Angular 10 and 2", "Angular", True),
        ("c++ only", "c++", True),  # metacharacters are escaped
        ("(a+)+ literally", "(a+)+", True),
        ("aaaa", "(a+)+", False),
    ],
)
def test_has_token(text: str, keyword: str, hit: bool) -> None:
    assert has_token(text, keyword) is hit


@pytest.mark.parametrize(
    ("kw", "fmt", "prov"),
    [
        ({"work_format": "office", "description": "fully remote"}, "office", "explicit"),
        ({"location": "Київ, віддалено"}, "remote", "parsed"),
        ({"description": "Remote or office in Kyiv"}, "remote", "parsed"),
        ({"description": "Hybrid work: 2 days in the office"}, "hybrid", "parsed"),
        ({"description": "Формат роботи: гібрид"}, "hybrid", "parsed"),
        ({"description": "Гібридний формат роботи"}, "hybrid", "parsed"),
        ({"tags": ["onsite"]}, "office", "parsed"),
        ({"description": "You will work from the office"}, "office", "parsed"),
        ({"description": "Робота в офісі"}, "office", "parsed"),
        ({"description": "Офіс у Львові"}, "office", "parsed"),
        # bare tokens are not a work mode
        ({"description": "We build hybrid mobile apps with Ionic"}, None, "unknown"),
        ({"description": "Experience with MS Office add-ins"}, None, "unknown"),
        ({"description": "Back office automation"}, None, "unknown"),
        ({"description": "We have our offices in Kyiv"}, None, "unknown"),
        ({"location": "Kyiv"}, None, "unknown"),  # no remote mention is not office
    ],
)
def test_work_format(kw: dict[str, Any], fmt: str | None, prov: str) -> None:
    e = enrich(vac(**kw))
    assert (e.work_format, e.provenance["work_format"]) == (fmt, prov)


@pytest.mark.parametrize(
    ("kw", "regions", "prov"),
    [
        ({"location": "Countries of Europe or Ukraine"}, ["Europe", "Ukraine"], "explicit"),
        ({"location": "Worldwide"}, ["Worldwide"], "explicit"),
        ({"title": "Engineer (Remote, US only)"}, ["US"], "parsed"),
        ({"description": "Must be based in the United Kingdom."}, ["UK"], "parsed"),
        (
            {"location": "Poland", "description": "Candidates should be located in Germany"},
            ["Poland", "Germany"],
            "explicit",
        ),
        ({"description": "Join us! Our US clients love it."}, [], "unknown"),
        ({"description": "Contact us only via email."}, [], "unknown"),
        ({"description": "Our HQ is based in the US. We hire across Ukraine"}, [], "unknown"),
        ({"description": "The company is located in the UK"}, [], "unknown"),
        ({"location": "Kyiv"}, [], "unknown"),
        # a list is read whole, on either side of the cue
        ({"title": "Dev (US & Canada only)"}, ["US", "Canada"], "parsed"),
        (
            {"description": "You must be based in the EU, UK or Ukraine"},
            ["Europe", "Ukraine", "UK"],
            "parsed",
        ),
        ({"description": "Our HQ is located in the US only"}, [], "unknown"),
        ({"description": "Candidates must be living in România"}, ["Romania"], "parsed"),
        # names inside other names
        ({"location": "South Africa"}, ["South Africa"], "explicit"),
        ({"location": "Belfast, Northern Ireland"}, ["UK"], "explicit"),
        ({"location": "New South Wales"}, [], "unknown"),
        ({"location": "New Mexico"}, [], "unknown"),
    ],
)
def test_remote_regions(kw: dict[str, Any], regions: list[str], prov: str) -> None:
    e = enrich(vac(**kw))
    assert (e.remote_regions, e.provenance["remote_regions"]) == (regions, prov)


@pytest.mark.parametrize(
    ("kw", "levels", "prov"),
    [
        ({"seniority": "Senior", "title": "Junior Dev"}, {"senior"}, "explicit"),
        ({"seniority": "???", "title": "Junior Dev"}, {"junior"}, "parsed"),
        ({"title": "Middle/Senior Angular Developer"}, {"middle", "senior"}, "parsed"),
        ({"title": "Strong Middle Frontend"}, {"middle"}, "parsed"),
        ({"title": "Senior II Engineer"}, {"senior"}, "parsed"),
        ({"title": "Team Lead Frontend"}, {"lead"}, "parsed"),
        ({"title": "Trainee / Intern"}, {"intern"}, "parsed"),
        ({"title": "Principal Engineer"}, {"principal"}, "parsed"),
        ({"title": "Leading Frontend Developer"}, set(), "unknown"),
    ],
)
def test_seniority(kw: dict[str, Any], levels: set[str], prov: str) -> None:
    e = enrich(vac(**kw))
    assert (e.seniority_levels, e.provenance["seniority_levels"]) == (levels, prov)


@pytest.mark.parametrize(
    ("kw", "years", "prov"),
    [
        ({"experience_years": 2, "description": "5+ years"}, 2, "explicit"),
        ({"description": "5+ years of commercial experience"}, 5, "parsed"),
        ({"description": "3-5 years with Angular"}, 3, "parsed"),
        ({"description": "at least 4 years in frontend"}, 4, "parsed"),
        ({"description": "досвід від 2 років"}, 2, "parsed"),
        ({"description": "3 роки досвіду з Angular"}, 3, "parsed"),
        ({"description": "1,5+ years"}, 1.5, "parsed"),
        ({"description": "5+ years total, 2+ years of Angular"}, 2, "parsed"),
        ({"description": "We have been on the market for 10 years."}, None, "unknown"),
        ({"description": "Our company has 10+ years on the market"}, None, "unknown"),
        ({"description": "Компанія з 15+ роками на ринку"}, None, "unknown"),
        ({"description": "With 12 years of experience in fintech, we build"}, None, "unknown"),
        ({"description": "We need 2+ years with Angular and 5+ years overall"}, 2, "parsed"),
        ({"description": "Our requirements: 2+ years React; 5+ years in IT"}, 2, "parsed"),
        # a skipped value below the kept ones makes it ambiguous: a skip never raises the result
        (
            {
                "description": "Requirements: 5+ years of JS; "
                "2+ years of Angular, our stack is modern"
            },
            None,
            "unknown",
        ),
        (
            {"description": "5+ years with Angular. Our company has 10+ years on the market"},
            5,
            "parsed",
        ),
    ],
)
def test_min_years(kw: dict[str, Any], years: float | None, prov: str) -> None:
    e = enrich(vac(**kw))
    assert (e.min_years, e.provenance["min_years"]) == (years, prov)


@pytest.mark.parametrize(
    ("kw", "salary"),
    [
        # explicit: period defaults to month (Decisions #8); missing currency stays None
        ({"salary_min": 3500, "salary_currency": " usd "}, (3500, None, "USD", "month", None)),
        ({"salary_max": 2000, "salary_period": "year"}, (None, 2000, None, "year", None)),
        # text
        ({"description": "Salary: 4000-5000 USD gross"}, (4000, 5000, "USD", "month", True)),
        ({"description": "Зарплата від $3000"}, (3000, None, "USD", "month", None)),
        ({"description": "Salary up to $2000 net"}, (None, 2000, "USD", "month", False)),
        ({"description": "Rate: $25 per hour"}, (25, 25, "USD", "hour", None)),
        ({"description": "Rate: $30/h"}, (30, 30, "USD", "hour", None)),
        ({"description": "Rate: $30/hour"}, (30, 30, "USD", "hour", None)),
        ({"description": "Annual salary: $48000"}, (48000, 48000, "USD", "year", None)),
        ({"description": "Salary €60k annually"}, (60000, 60000, "EUR", "year", None)),
        ({"description": "Hourly rate: $30"}, (30, 30, "USD", "hour", None)),
        ({"description": "Ставка 1000 грн на годину"}, (1000, 1000, "UAH", "hour", None)),
        ({"description": "Rate: $30 per hundred words"}, (30, 30, "USD", "month", None)),
        ({"description": "ЗП 100 000 грн. на місяць"}, (100000, 100000, "UAH", "month", None)),
        ({"description": "Pay range: from 3,000 to 4,500 zł"}, (3000, 4500, "PLN", "month", None)),
        ({"description": "Salary 4.5k-5k $ on .NET stack"}, (4500, 5000, "USD", "month", None)),
        ({"title": "$4000 Angular Developer"}, (4000, 4000, "USD", "month", None)),
        # the period must follow the amount in the same clause
        ({"description": "Salary $4000 + annual bonus"}, (4000, 4000, "USD", "month", None)),
        (
            {"description": "Salary 4000 USD. 24 days of vacation per year"},
            (4000, 4000, "USD", "month", None),
        ),
        (
            {"description": "Salary $4000, salary review once a year"},
            (4000, 4000, "USD", "month", None),
        ),
        (
            {"description": "Salary $4000, annual performance review"},
            (4000, 4000, "USD", "month", None),
        ),
        (
            {"description": "Salary: 3000-4000 USD/month, paid 20 days per year"},
            (3000, 4000, "USD", "month", None),
        ),
        # no salary cue, or not a salary amount
        ({"description": "Оплата курсів англійської до 2000 грн"}, None),
        ({"description": "Compensation for gym up to $50"}, None),
        ({"description": "We pay for courses up to $500"}, None),
        ({"description": "Angular17, 5+ years, team of 12."}, None),
        ({"description": "Medical insurance up to $500. Salary competitive"}, None),
        ({"description": "We raised $10M"}, None),
        ({"description": "Salary: we raised $10M last year"}, None),
        ({"description": "$1000 equipment budget"}, None),
        ({"title": "Angular Developer", "description": "x " * 25_000 + "Salary $4000"}, None),
    ],
)
def test_salary(kw: dict[str, Any], salary: tuple[Any, ...] | None) -> None:
    e = enrich(vac(**kw))
    got = (e.salary_min, e.salary_max, e.salary_currency, e.salary_period, e.salary_gross)
    if salary is None:
        assert got == (None,) * 5 and e.provenance["salary"] == "unknown"
    else:
        assert got == salary
        assert e.provenance["salary"] == (
            "explicit" if "salary_min" in kw or "salary_max" in kw else "parsed"
        )


@pytest.mark.parametrize(
    ("kw", "level", "prov"),
    [
        ({"english_level": "B2", "description": "C1 English"}, "B2", "explicit"),
        ({"english_level": "None"}, "none", "explicit"),
        ({"english_level": "Upper-Intermediate"}, "B2", "explicit"),
        ({"english_level": "fluent", "description": "English: B1"}, "B1", "parsed"),
        ({"description": "Upper-Intermediate English or higher."}, "B2", "parsed"),
        ({"description": "English B2, C1 is a plus."}, "B2", "parsed"),
        ({"description": "Англійська: pre-intermediate"}, "A2", "parsed"),
        ({"description": "Advanced Excel. Good English."}, None, "unknown"),
        ({"description": "Fluent English."}, None, "unknown"),
        ({"description": "English for communication with native speakers"}, None, "unknown"),
        ({"description": "Native English is a must"}, "C2", "parsed"),
        ({"description": "English: native"}, "C2", "parsed"),
        ({"english_level": "Native"}, "C2", "explicit"),
    ],
)
def test_english(kw: dict[str, Any], level: str | None, prov: str) -> None:
    e = enrich(vac(**kw))
    assert (e.english_level, e.provenance["english_level"]) == (level, prov)


@pytest.mark.parametrize(
    ("kw", "types", "prov"),
    [
        ({"employment_type": "Full Time", "description": "part-time"}, {"full-time"}, "explicit"),
        (
            {"employment_type": "???", "title": "PARTTIME Shopify Developer"},
            {"part-time"},
            "parsed",
        ),
        ({"description": "Співпраця через ФОП, 3 група."}, {"b2b"}, "parsed"),
        ({"tags": ["freelance"]}, {"freelance"}, "parsed"),
        ({"description": "Contractor role, B2B"}, {"contract", "b2b"}, "parsed"),
        ({"description": "Write smart contract code"}, set(), "unknown"),
    ],
)
def test_employment(kw: dict[str, Any], types: set[str], prov: str) -> None:
    e = enrich(vac(**kw))
    assert (e.employment_types, e.provenance["employment_types"]) == (types, prov)


def test_empty_vacancy_is_all_unknown() -> None:
    e = enrich(vac())
    assert e.provenance == dict.fromkeys(_PROVENANCE_KEYS, "unknown")


def test_huge_numbers_are_ignored() -> None:
    e = enrich(vac(description="salary $" + "9" * 400))
    assert (e.salary_min, e.salary_max, e.provenance["salary"]) == (None, None, "unknown")
    assert _text_salary("Salary $4000-" + "9" * 30) == (4000, 4000, "USD", "month", None)
    assert _text_salary("Salary: 1,000,000,000 USD") is None  # above 10M: not a salary
    assert enrich(vac(description="9" * 400 + " years experience")).min_years is None
    assert enrich(vac(description="99 years experience")).min_years is None


@pytest.mark.parametrize(
    "kw",
    [
        {"salary_min": 10**400, "description": "Salary $4000"},
        {"salary_max": -1, "description": "Salary $4000"},
        {"salary_min": 3000, "salary_max": 10**12},
    ],
)
def test_implausible_explicit_salary_is_missing(kw: dict[str, Any]) -> None:
    e = enrich(vac(**kw))  # no text fallback either
    assert (e.salary_min, e.salary_max, e.provenance["salary"]) == (None, None, "unknown")


@pytest.mark.parametrize("years", [float("nan"), float("inf"), -1.0, 51.0, 1e300])
def test_implausible_explicit_years_are_missing(years: float) -> None:
    e = enrich(vac(experience_years=years, description="3+ years of experience"))
    assert (e.min_years, e.provenance["min_years"]) == (None, "unknown")


def test_long_whitespace_is_linear() -> None:
    text = "a" + " " * 100_000 + "x"
    start = time.perf_counter()
    assert _text_salary(text) is None
    assert enrich(vac(title=text, description=text, location=text)).salary_min is None
    assert time.perf_counter() - start < 0.5


def test_region_table_is_consistent() -> None:
    assert [r for r in _REGIONS if regions_in(r) != [r]] == []  # finds its own name, only that
    assert {c for kids in REGION_PARENTS.values() for c in kids} <= set(_REGIONS)


@pytest.mark.parametrize("text", [" x only" * 7000, " Ukraine only" * 3800, "Ukraine " * 6000])
def test_restriction_scan_is_bounded(text: str) -> None:
    start = time.perf_counter()
    _restriction("", text + " only")
    assert time.perf_counter() - start < 2


def test_clean_text_matches_the_regex_it_replaced() -> None:
    def old(t: str) -> str:
        return re.sub(r"\s+", lambda m: "\n" if "\n" in m[0] else " ", t).strip()

    rnd = random.Random(7)
    alphabet = ["a", "б", " ", "\t", "\n", "\r", "\xa0", "\u2028", "\x1c", "\f"]
    for _ in range(2000):
        t = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 12)))
        assert clean_text(t) == old(t), repr(t)
