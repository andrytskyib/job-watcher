from typing import Any

from app.scrapers.base import BaseScraper, VacancyDTO


class DjinniScraper(BaseScraper):
    """djinni.co job list: JSON-LD JobPosting + card metadata. See docs/SOURCES.md#djinni."""

    name = "djinni"

    def parse(self, raw: str, params: dict[str, Any]) -> list[VacancyDTO]:
        # TODO(next task): implement against tests/fixtures/djinni/ (tests are xfail until then).
        raise NotImplementedError
