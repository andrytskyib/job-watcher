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
