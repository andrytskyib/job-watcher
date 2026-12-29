"""Scraper contract. See docs/SOURCES.md before adding or changing a scraper."""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Annotated, Any, ClassVar, Literal, Protocol

from pydantic import AfterValidator, BaseModel, Field, model_validator

WorkFormat = Literal["remote", "hybrid", "office"]
SalaryPeriod = Literal["hour", "month", "year"]


def _cap(n: int) -> AfterValidator:
    """Truncate untrusted scraped text to n chars: defence in depth for the DB and the UI."""
    return AfterValidator(lambda s: s[:n] if s is not None else s)


def _cap_tags(tags: list[str]) -> list[str]:
    return [t[:100] for t in tags[:50]]


def _real_expiry(d: datetime | None) -> datetime | None:
    """A date before 2001 (0, 1970-01-01) is a placeholder: unknown, and unknown never hides."""
    return d if d is not None and d.year > 2000 else None


Short = Annotated[str, _cap(300)]
MAX_DESCRIPTION = 100_000


class VacancyDTO(BaseModel):
    """What a parser extracts: only facts the source states. None = the source didn't say.

    Values derived from free text (seniority from the title, salary from the description…)
    belong to the enricher, not the parser.
    """

    source: str  # scraper name, e.g. "dou"
    external_id: str
    url: str
    title: Short
    company: Short = ""
    # raw, e.g. "Київ, Львів" or "Countries of Europe or Ukraine"
    location: Annotated[str | None, _cap(300)] = None
    work_format: WorkFormat | None = None
    employment_type: Annotated[str | None, _cap(300)] = None
    seniority: Annotated[str | None, _cap(300)] = None
    experience_years: float | None = None
    english_level: str | None = None  # "A1".."C2", or "none" = explicitly not required
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    salary_period: SalaryPeriod | None = None
    description: Annotated[str, _cap(MAX_DESCRIPTION)] = ""  # plain text, no HTML
    description_is_full: bool = False  # False = snippet only: must-have can't MISMATCH on it
    tags: Annotated[list[str], AfterValidator(_cap_tags)] = Field(default_factory=list)
    category: str | None = None
    industry: Annotated[str | None, _cap(100)] = None
    published_at: datetime | None = None  # naive UTC
    # naive UTC; past it the job is not shown
    expires_at: Annotated[datetime | None, AfterValidator(_real_expiry)] = None

    @model_validator(mode="before")
    @classmethod
    def _cut_is_not_full(cls, data: Any) -> Any:
        """A cut description lost text: must-have can't MISMATCH on what the cap removed."""
        d = data.get("description") if isinstance(data, dict) else None
        if isinstance(d, str) and len(d) > MAX_DESCRIPTION:
            data = {**data, "description_is_full": False}
        return data


class Fetcher(Protocol):
    """HTTP access for scrapers. Production: polite client (robots, UA, delay, cache).
    Tests: a fixture fetcher. Scrapers never create their own HTTP client."""

    async def get_text(self, url: str, params: dict[str, Any] | None = None) -> str: ...


class BaseScraper(ABC):
    name: ClassVar[str]  # registry key; sources.yaml refers to the class name
    # fetch() returns every open job of the search. Only then does a missing job mean a closed one;
    # from a list of the newest jobs it may just have scrolled off.
    complete_listing: ClassVar[bool] = False

    def __init__(self, fetcher: Fetcher) -> None:
        self.fetcher = fetcher

    async def fetch(self, base_url: str, params: dict[str, Any]) -> list[VacancyDTO]:
        return self.parse(await self.fetcher.get_text(base_url, params), params)

    @abstractmethod
    def parse(self, raw: str, params: dict[str, Any]) -> list[VacancyDTO]:
        """Pure function of the page text: this is what fixture tests exercise."""
