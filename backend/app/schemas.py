from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.filters.profile import FilterProfile
from app.models import Status, check_scraper_name


class VacancyFilters(BaseModel):
    """Query params for GET /api/vacancies; also the shape of SavedFilter.criteria."""

    q: str | None = None
    include: list[str] = []
    exclude: list[str] = []
    sources: list[Annotated[str, AfterValidator(check_scraper_name)]] = []
    remote: bool | None = None
    location: str | None = None
    salary_min: int | None = Field(None, ge=0)
    seniority: list[str] = []
    employment_type: list[str] = []
    status: list[Status] = []
    days: int | None = Field(None, ge=1, description="Published within N days (1, 3, 7…)")
    exclude_companies: list[str] = []
    show_duplicates: bool = False


class VacancyQuery(VacancyFilters):
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    sort: Literal["date", "-date", "salary", "-salary"] = "-date"


class DuplicateRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    source: str
    url: str


class VacancyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    external_id: str
    url: str
    title: str
    company: str
    location: str | None
    work_format: Literal["remote", "hybrid", "office"] | None  # None = unknown
    employment_type: str | None
    seniority: str | None
    salary_min: int | None
    salary_max: int | None
    salary_currency: str | None
    description: str
    tags: list[str]
    published_at: datetime | None
    first_seen_at: datetime
    last_seen_at: datetime
    status: Status
    notes: str
    dedupe_key: str
    provenance: dict[str, str]
    experience_years: float | None
    english_level: str | None
    industry: str | None
    description_is_full: bool
    closed_at: datetime | None
    missed_runs: int
    reposted_from: int | None
    duplicates: list[DuplicateRef] = []


class VacancyPage(BaseModel):
    items: list[VacancyOut]
    total: int
    page: int
    page_size: int


class VacancyUpdate(BaseModel):
    status: Status | None = None
    notes: str | None = None


class SavedFilterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    criteria: VacancyFilters = VacancyFilters()
    notify: bool = False


class SavedFilterPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    criteria: VacancyFilters | None = None
    notify: bool | None = None


class SavedFilterOut(SavedFilterIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    profile: FilterProfile = FilterProfile()
    notify: bool = False  # Telegram per profile (#11 sends)


class ProfilePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    profile: FilterProfile | None = None
    notify: bool | None = None
    is_active: bool | None = Field(None, description="true deactivates every other profile")


class ProfileStats(BaseModel):
    matches: int = 0
    filtered_out: int = 0
    new_24h: int = Field(0, description="Matches first seen in the last 24 hours")


class ProfileOut(ProfileIn):
    id: int
    is_active: bool
    stats: ProfileStats


class SourceCounts(BaseModel):
    found: int
    new: int


class RunSummaryOut(BaseModel):
    per_source: dict[str, SourceCounts]
    errors: dict[str, str]  # untrusted page text: render as text, never innerHTML
    visible: int
    hidden: int


class ScrapeRunOut(BaseModel):
    id: int
    source: str
    started_at: datetime
    finished_at: datetime | None
    found_count: int
    new_count: int
    error: str | None  # untrusted page text: render as text, never innerHTML


class SourceStatusOut(BaseModel):
    name: str
    scraper: str
    enabled: bool  # from sources.yaml
    last_run_at: datetime | None  # null = never ran
    last_status: str | None
    last_error: str | None  # untrusted page text: render as text, never innerHTML
