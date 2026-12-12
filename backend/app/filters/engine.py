"""Filter engine: enrich -> evaluate every configured filter -> decide.

Contract (docs/FILTERS.md): pure function, no DB, no network. `rates` converts any currency to
USD (1 unit = rates[cur] USD); `now` is naive UTC, injected for deterministic tests.
Golden table: tests/filters/golden_cases.yaml. Every rule change adds or updates a row there.
"""

from datetime import datetime

from app.filters.profile import Decision, FilterProfile
from app.scrapers.base import VacancyDTO


def evaluate(
    profile: FilterProfile, vacancy: VacancyDTO, *, rates: dict[str, float], now: datetime
) -> Decision:
    # TODO(next task): implement test-first against the golden table (tests are xfail now).
    raise NotImplementedError
