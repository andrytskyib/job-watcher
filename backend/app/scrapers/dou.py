from typing import Any

from app.scrapers.base import BaseScraper, VacancyDTO


class DouScraper(BaseScraper):
    """jobs.dou.ua RSS feed per category. Quirks and field mapping: docs/SOURCES.md#dou."""

    name = "dou"

    def parse(self, raw: str, params: dict[str, Any]) -> list[VacancyDTO]:
        # TODO(next task): implement against tests/fixtures/dou/ (tests are xfail until then).
        raise NotImplementedError
