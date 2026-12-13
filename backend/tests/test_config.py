from collections.abc import Callable

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.sources_config import Defaults, SourceConfig


@pytest.mark.parametrize("rate", [0, -1, float("inf"), float("nan")])
def test_rates_must_be_positive_and_finite(rate: float) -> None:
    with pytest.raises(ValidationError):
        Settings(rates={"USD": rate})


@pytest.mark.parametrize(
    "bad",
    [
        lambda: Defaults(user_agent="x", interval_minutes=0),
        lambda: Defaults(user_agent="x", jitter_minutes=-1),
        lambda: SourceConfig(name="a", scraper="DouScraper", base_url="u", interval_minutes=-5),
    ],
)
def test_schedule_minutes_are_bounded(bad: Callable[[], object]) -> None:
    with pytest.raises(ValidationError):
        bad()
