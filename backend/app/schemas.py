from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
)

from app.filters.profile import (
    MAX_SALARY,
    Category,
    EmploymentType,
    EnglishLevel,
    FilterName,
    FilterProfile,
    FilterResult,
    Hour,
    KeywordRule,
    SalaryPrefs,
    Seniority,
    TimezonePrefs,
    WorkFormatPrefs,
)
from app.models import InviteKind, Role, Status, check_scraper_name
from app.services.passwords import MAX_LENGTH, MIN_LENGTH

Text = Annotated[str, StringConstraints(max_length=200)]
Kw = Annotated[str, StringConstraints(max_length=100)]


def _no_blanks(v: list[str]) -> list[str]:
    """`?must=` is no keyword, not a keyword "" that nothing contains (that would drop all)."""
    return [s.strip() for s in v if s.strip()]


# bounded: per-request engine work and the cache grow with these
Kws = Annotated[list[Kw], Field(max_length=50), AfterValidator(_no_blanks)]


# Printable ASCII only: Python and Postgres then agree on lower(), and no look-alike letters.
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=320, pattern=r"^[!-?A-~]+@[!-?A-~]+$"
    ),
]
NewPassword = Annotated[str, StringConstraints(min_length=MIN_LENGTH, max_length=MAX_LENGTH)]
AnyPassword = Annotated[str, StringConstraints(max_length=1000)]  # one to check, not to set


class LoginIn(BaseModel):
    email: Email
    password: AnyPassword


class PasswordChange(BaseModel):
    current_password: AnyPassword
    new_password: NewPassword


class MeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    role: Role


class TokenIn(BaseModel):
    token: Annotated[str, StringConstraints(max_length=200)]


class AcceptIn(TokenIn):
    password: NewPassword


class InviteInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    email: str
    kind: InviteKind
    role: Role | None  # invites only


class InviteIn(BaseModel):
    email: Email
    role: Role = Role.user


class LinkOut(BaseModel):
    email: str
    kind: InviteKind
    token: str = Field(description="Shown once: the link is /invite/<token>")
    expires_at: datetime


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    role: Role
    is_active: bool
    last_login_at: datetime | None  # null = never


class InviteOut(BaseModel):
    id: int
    email: str
    role: Role
    expires_at: datetime
    expired: bool


class UsersOut(BaseModel):
    users: list[UserOut]
    invites: list[InviteOut] = Field(description="Not accepted yet, expired ones included")


class UserPatch(BaseModel):
    role: Role | None = None
    is_active: StrictBool | None = None


class ProfileQuery(BaseModel):
    """Query params for a FilterProfile working copy (the list and the detail endpoint).

    Names and rules: docs/UI_DESIGN.md (*URL query params*). An absent param = filter not
    configured. Retired params still map to their new names, so old links keep working.
    """

    # profile fields
    profile: int | None = Field(None, description="Base profile id: the Save target, loads nothing")
    categories: list[Category] = []
    must: Kws = []
    must_mode: Literal["any", "all"] = "any"
    nice: Kws = []
    exclude_kw: Kws = []
    remote_ok: bool | None = None
    hybrid_ok: bool | None = None
    office_ok: bool | None = None
    locations: Kws = []
    country: Text | None = None
    seniority: list[Seniority] = []
    employment_type: list[EmploymentType] = []
    salary_min: int | None = Field(None, ge=0, le=MAX_SALARY)
    salary_max: int | None = Field(
        None, ge=0, le=MAX_SALARY, description="Ignored without salary_min"
    )
    currency: str = Field("USD", min_length=3, max_length=3)
    period: Literal["hour", "month", "year"] = "month"
    english: EnglishLevel | None = None
    tz: str | None = Field(None, max_length=64)
    work_from: Hour = 9
    work_to: Hour = 18
    overlap: int = Field(4, ge=0, le=24)
    blacklist: Kws = []
    whitelist: Kws = []
    domains: Kws = []
    agency: Literal["show", "penalize", "hide"] = "show"
    relocation: Literal["hide"] | None = None
    days: int | None = Field(None, ge=1, le=3650, description="Published within N days (1, 3, 7…)")
    # retired (docs/UI_DESIGN.md, *Retired and changed params*)
    include: Kws = Field([], description="Retired: must with must_mode=any")
    exclude: Kws = Field([], description="Retired: exclude_kw")
    exclude_companies: Kws = Field([], description="Retired: blacklist")
    location: Text | None = Field(None, description="Retired: locations")
    remote: bool | None = Field(None, description="Retired: true = remote_ok only; false ignored")

    def to_profile(self) -> FilterProfile:
        flags = (self.remote_ok, self.hybrid_ok, self.office_ok)
        if self.remote and flags == (None, None, None):
            flags = (True, False, False)
        locations = self.locations or ([self.location] if self.location else [])
        work_format = None
        if flags != (None, None, None) or locations or self.country:
            remote_ok, hybrid_ok, office_ok = (f is not False for f in flags)
            work_format = WorkFormatPrefs(
                remote_ok=remote_ok,
                hybrid_ok=hybrid_ok,
                office_ok=office_ok,
                my_locations=locations,
                my_country=self.country,
            )
        must, mode = (self.must, self.must_mode) if self.must else (self.include, "any")
        return FilterProfile(
            categories=self.categories,
            must_have=KeywordRule(keywords=must, mode=mode),
            nice_to_have=self.nice,
            work_format=work_format,
            seniority=self.seniority,
            salary=None
            if self.salary_min is None
            else SalaryPrefs(
                min=self.salary_min,
                max=self.salary_max,
                currency=self.currency.upper(),
                period=self.period,
            ),
            exclude_keywords=self.exclude_kw or self.exclude,
            company_blacklist=self.blacklist or self.exclude_companies,
            company_whitelist=self.whitelist,
            employment_types=self.employment_type,
            english_level=self.english,
            max_age_days=self.days,
            accept_relocation=False if self.relocation else None,
            timezone=None
            if self.tz is None
            else TimezonePrefs(
                tz=self.tz,
                work_hours=(self.work_from, self.work_to),
                min_overlap_hours=self.overlap,
            ),
            agency_mode=self.agency,
            excluded_domains=self.domains,
        )


class VacancyQuery(ProfileQuery):
    """Query params for GET /api/vacancies: a FilterProfile working copy plus view params."""

    q: Text | None = None
    sources: list[Annotated[str, AfterValidator(check_scraper_name)]] = []
    status: list[Status] = []
    show_duplicates: bool = False
    tab: Literal["matches", "filtered"] = "matches"
    sort: Literal["-score", "date", "-date", "salary", "-salary"] | None = Field(
        None, description="Default -score on matches, -date on filtered (-score there = -date)"
    )
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)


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
    # The signed-in user's own (UserVacancyState); the defaults mean "no row".
    status: Status = Status.new
    status_changed_at: datetime | None = None  # null = never moved (or before #17): no guessed age
    notes: str = ""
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
    # Evaluated against the request's working copy (ADR 0007)
    score: int | None = Field(None, description="0..100; null on the filtered tab (hidden)")
    match_reasons: list[str] = []
    unverified: list[FilterName] = Field([], description="Filters that returned UNKNOWN")
    mismatch_reasons: list[str] = Field([], description="Hard MISMATCH reasons (filtered tab)")
    salary_usd_min: int | None = Field(None, description="salary_min in USD; null if USD/unknown")
    salary_usd_max: int | None = Field(None, description="salary_max in USD; null if USD/unknown")


class TabCounts(BaseModel):
    matches: int
    filtered: int


class Summary(BaseModel):
    """Counts for the dashboard (docs/UI_DESIGN.md, screen 7); no profile applied."""

    by_source: dict[str, int]
    by_status: dict[Status, int] = Field(description="The caller's own; zeros included")
    new_24h: int = Field(description="Posted (published_at, else first seen) within 24 h")


class VacancyPage(BaseModel):
    items: list[VacancyOut]
    total: int  # items in the requested tab
    counts: TabCounts
    page: int
    page_size: int


class DecisionOut(BaseModel):
    """The decision trace for one vacancy, evaluated at request time (ADR 0007)."""

    visible: bool
    score: int
    results: list[FilterResult] = Field(description="Configured filters only")
    profile: str | None = Field(description="Base profile name; null = none (URL params only)")
    evaluated_at: datetime


class VacancyDetail(VacancyOut):
    decision: DecisionOut


class VacancyUpdate(BaseModel):
    status: Status | None = None
    notes: str | None = Field(None, max_length=10_000)  # any user can write one per vacancy


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    profile: FilterProfile = FilterProfile()
    notify: bool = False  # Telegram per profile (#11 sends)


class ProfilePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    profile: FilterProfile | None = None
    notify: bool | None = None
    is_active: bool | None = Field(None, description="true deactivates every other profile")


def _not_zero(v: int) -> int:
    if v == 0:
        raise ValueError("not a chat id")
    return v


# Telegram: at most 52 significant bits (so a JS number holds it too); negative = a group.
ChatId = Annotated[StrictInt, Field(ge=-(2**52), le=2**52), AfterValidator(_not_zero)]


class TelegramChat(BaseModel):
    chat_id: ChatId | None = Field(description="null removes it: no messages")


class TelegramStatus(BaseModel):
    configured: bool = Field(description="The server has a bot token (never sent)")
    bot_username: str | None = Field(description="null = not known")
    chat_id: int | None = Field(description="Your chat; null = no messages")


class ProfileStats(BaseModel):
    """From the stored decisions. Only the active profile is evaluated by each run, so an
    inactive one shows the counts from the last run while it was active, and a profile edited
    since then shows its old counts until the next run (the list is evaluated on the fly,
    ADR 0007)."""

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
    # Not visible/hidden: they come from every user's active profile.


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
    enabled: bool  # sources.yaml AND the UI toggle (Source.enabled)
    enabled_in_config: bool  # sources.yaml alone; false locks the UI toggle
    last_run_at: datetime | None  # null = never ran
    last_status: str | None
    last_error: str | None  # untrusted page text: render as text, never innerHTML
    next_run_at: datetime | None  # null = scheduler not running or source switched off


class SourcePatch(BaseModel):
    enabled: StrictBool
