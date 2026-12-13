import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.mark.parametrize("rate", [0, -1, float("inf"), float("nan")])
def test_rates_must_be_positive_and_finite(rate: float) -> None:
    with pytest.raises(ValidationError):
        Settings(rates={"USD": rate})
