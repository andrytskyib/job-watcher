import pytest

from app.filters.profile import FilterProfile
from app.models import FilterDecision, FilterProfileRow, Source, Vacancy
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


def test_filter_decision_round_trip(user, db, add) -> None:
    p = FilterProfile(name="Angular").model_dump()
    profile = FilterProfileRow(user_id=user.id, name="Angular", profile=p)
    db.add(profile)
    db.commit()
    v = add()
    db.add(
        FilterDecision(
            vacancy_id=v.id,
            profile_id=profile.id,
            visible=True,
            score=90,
            results=[],
            profile_version=1,
        )
    )
    db.commit()
    d = db.get(FilterDecision, (v.id, profile.id))
    assert d is not None and d.visible and d.evaluated_at is not None
    assert profile.is_active is False and profile.notify is False
