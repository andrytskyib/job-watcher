"""FilterProfile and decision types. Semantics: docs/FILTERS.md (read it before editing).

Core principle: only drop a vacancy on an explicit MISMATCH of a hard filter.
Missing or unknown data is never a reason to drop.
"""

from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator


class Verdict(StrEnum):
    MATCH = "MATCH"
    UNKNOWN = "UNKNOWN"
    MISMATCH = "MISMATCH"


class FilterName(StrEnum):
    category = "category"
    must_have = "must_have"
    nice_to_have = "nice_to_have"
    work_format = "work_format"
    seniority = "seniority"
    salary = "salary"
    exclude_keywords = "exclude_keywords"
    company = "company"
    employment_type = "employment_type"
    english = "english"
    age = "age"
    relocation = "relocation"
    timezone = "timezone"
    agency = "agency"
    domain = "domain"
    miltech = "miltech"


Category = Literal["javascript", "typescript", "frontend", "backend", "fullstack"]
Seniority = Literal["intern", "junior", "middle", "senior", "lead", "principal"]
EmploymentType = Literal["full-time", "part-time", "contract", "b2b", "freelance"]
EnglishLevel = Literal["A1", "A2", "B1", "B2", "C1", "C2"]


class KeywordRule(BaseModel):
    keywords: list[str] = []
    mode: Literal["any", "all"] = "any"


class WorkFormatPrefs(BaseModel):
    remote_ok: bool = True
    hybrid_ok: bool = True
    office_ok: bool = True
    my_locations: list[str] = []  # cities, matched via aliases (Kyiv/Kiev/Київ)
    # where I can work: remote restrictions, and offices if no cities. Capped: each name costs
    # ~100 regex searches (200 chars = the old single field's limit)
    my_countries: Annotated[
        list[Annotated[str, StringConstraints(max_length=200)]], Field(max_length=50)
    ] = []

    @model_validator(mode="before")
    @classmethod
    def _one_country(cls, data: Any) -> Any:
        """Profiles saved before #30 hold one `my_country`: read it as a list of one."""
        if not isinstance(data, dict) or "my_country" not in data:
            return data
        old = data["my_country"]
        rest = {k: v for k, v in data.items() if k != "my_country"}
        return {"my_countries": [old] if old else [], **rest}


MAX_SALARY = 10_000_000
Hour = Annotated[int, Field(ge=0, le=24)]


class SalaryPrefs(BaseModel):
    min: int = Field(ge=0, le=MAX_SALARY)
    max: int | None = Field(None, ge=0, le=MAX_SALARY)
    currency: str = "USD"
    period: Literal["hour", "month", "year"] = "month"


class TimezonePrefs(BaseModel):
    tz: str = "Europe/Kyiv"
    work_hours: tuple[Hour, Hour] = (9, 18)  # local hours
    min_overlap_hours: int = Field(4, ge=0, le=24)


class FilterProfile(BaseModel):
    """Everything the user filters on. Empty/None = filter not configured (SKIPPED);
    only miltech is on by default.
    Shaped so a future CV parser can fill it."""

    name: str = "default"
    notify: bool = False
    categories: list[Category] = []  # hard
    must_have: KeywordRule = KeywordRule()  # hard
    nice_to_have: list[str] = []  # soft: score only
    work_format: WorkFormatPrefs | None = None  # hard
    seniority: list[Seniority] = []  # hard
    salary: SalaryPrefs | None = None  # hard when set
    exclude_keywords: list[str] = []  # hard, title + description
    company_blacklist: list[str] = []  # hard
    company_whitelist: list[str] = []  # soft: score boost
    employment_types: list[EmploymentType] = []  # hard
    english_level: EnglishLevel | None = None  # mine; hard
    max_age_days: int | None = Field(None, ge=1)  # hard
    accept_relocation: bool | None = (
        None  # None = not configured; False = drop "relocation required"
    )
    timezone: TimezonePrefs | None = None  # hard
    agency_mode: Literal["show", "penalize", "hide"] = "show"  # hide = hard
    excluded_domains: list[str] = []  # hard, e.g. gambling, crypto, defense, adult
    miltech_mode: Literal["show", "hide"] = "hide"  # hard; the only filter on by default


class FilterResult(BaseModel):
    filter: FilterName
    verdict: Verdict
    hard: bool
    reason: str  # human-readable, shown in the UI and the decision trace


class Decision(BaseModel):
    visible: bool  # False iff some hard filter returned MISMATCH
    score: int = Field(ge=0, le=100)
    results: list[FilterResult]  # only configured filters; unconfigured = absent (SKIPPED)

    @property
    def unverified(self) -> list[FilterName]:
        return [r.filter for r in self.results if r.verdict is Verdict.UNKNOWN]
