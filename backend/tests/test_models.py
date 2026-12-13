import pytest

from app.models import Source, Vacancy
from app.scrapers.registry import scraper_names


def test_source_kind_is_a_registered_scraper_name() -> None:
    assert {"dou", "djinni", "linkedin"} <= scraper_names()
    assert Vacancy(source="djinni").source == "djinni"
    assert Source(kind="linkedin").kind == "linkedin"
    with pytest.raises(ValueError, match="unknown source 'nope'"):
        Vacancy(source="nope")
    with pytest.raises(ValueError, match="unknown source"):
        Source(kind="linkedin_email")


def test_work_format_and_english_level_choices() -> None:
    v = Vacancy(work_format="hybrid", english_level="none")
    assert (v.work_format, v.english_level) == ("hybrid", "none")
    v.work_format = v.english_level = None  # unknown is always allowed
    with pytest.raises(ValueError, match="invalid work_format 'Remote'"):
        Vacancy(work_format="Remote")
    with pytest.raises(ValueError, match="invalid english_level"):
        Vacancy(english_level="fluent")
