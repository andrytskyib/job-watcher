from typing import Any

from app.scrapers.base import BaseScraper, VacancyDTO


class LinkedInEmailScraper(BaseScraper):
    """LinkedIn is NEVER scraped (ADR 0003). Plan: read LinkedIn job-alert emails over IMAP
    (IMAP_HOST/IMAP_USER/IMAP_PASSWORD/IMAP_FOLDER in .env), parse each alert's job cards.
    Disabled in config/sources.yaml by default."""

    name = "linkedin_email"

    def parse(self, raw: str, params: dict[str, Any]) -> list[VacancyDTO]:
        # TODO(linkedin-imap): IMAP fetch + alert-email parser. Needs an email fixture first.
        # Not the next task: planned after the core pipeline (docs/SOURCES.md).
        raise NotImplementedError
