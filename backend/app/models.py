import enum
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, get_args

from sqlalchemy import (
    CHAR,
    BigInteger,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, validates

from app.scrapers.base import SalaryPeriod

# Test hook: app.e2e swaps this to freeze the clock (FAKE_NOW, POST /__test__/clock).
fake_now: Callable[[], datetime | None] | None = None


def utcnow() -> datetime:
    # Stored as naive UTC everywhere (ADR 0011 §7).
    return (fake_now and fake_now()) or datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSONB, list[str]: JSONB}


class Status(enum.StrEnum):
    new = "new"
    saved = "saved"
    applied = "applied"
    interview = "interview"
    rejected = "rejected"
    hidden = "hidden"


class Role(enum.StrEnum):
    admin = "admin"
    user = "user"


class InviteKind(enum.StrEnum):
    invite = "invite"
    reset = "reset"


def _enum(e: type[enum.Enum]) -> Enum:
    return Enum(e, native_enum=False, length=20)


def check_scraper_name(value: str) -> str:
    from app.scrapers.registry import scraper_names  # lazy: scrapers import nothing from here

    if value not in scraper_names():
        raise ValueError(f"unknown source {value!r}; expected a scraper name")
    return value


_CHOICES = {  # None = unknown, always allowed
    "work_format": {"remote", "hybrid", "office"},
    "english_level": {"A1", "A2", "B1", "B2", "C1", "C2", "none"},  # none = not required
    "salary_period": set(get_args(SalaryPeriod)),
}


class User(Base):
    __tablename__ = "users"
    # With the check, the unique index is case-insensitive.
    __table_args__ = (CheckConstraint("email = lower(email)", name="ck_users_email_lower"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)  # schemas.Email normalizes it
    password_hash: Mapped[str] = mapped_column(String(255))  # services/passwords.py
    role: Mapped[Role] = mapped_column(_enum(Role))
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_login_at: Mapped[datetime | None]
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger)  # null = no messages


class UserSession(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(CHAR(64), primary_key=True)  # SHA-256 of the cookie token
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]  # absolute
    last_seen_at: Mapped[datetime]  # idle expiry counts from here
    user_agent: Mapped[str | None] = mapped_column(String(300))


class Invite(Base):
    """A single-use link: an invite (creates the account) or a reset (new password)."""

    __tablename__ = "invites"
    __table_args__ = (  # one outstanding link per email
        Index(
            "uq_invites_outstanding", "email", unique=True, postgresql_where=text("used_at IS NULL")
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True)  # SHA-256; token: never stored
    kind: Mapped[InviteKind] = mapped_column(_enum(InviteKind))
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[Role | None] = mapped_column(_enum(Role))  # invites only
    user_id: Mapped[int | None] = mapped_column(  # resets only
        ForeignKey("users.id", ondelete="CASCADE")
    )
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class Vacancy(Base):
    __tablename__ = "vacancies"
    __table_args__ = (UniqueConstraint("source", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(50))  # scraper name, validated below
    external_id: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(1000))
    title: Mapped[str] = mapped_column(String(500))
    company: Mapped[str] = mapped_column(String(300), default="")
    location: Mapped[str | None] = mapped_column(String(300))
    work_format: Mapped[str | None] = mapped_column(String(10))  # remote/hybrid/office, null
    employment_type: Mapped[str | None] = mapped_column(String(50))
    seniority: Mapped[str | None] = mapped_column(String(50))
    salary_min: Mapped[int | None]
    salary_max: Mapped[int | None]
    salary_currency: Mapped[str | None] = mapped_column(String(10))
    salary_period: Mapped[str | None] = mapped_column(String(10))  # hour/month/year, null = month
    category: Mapped[str | None] = mapped_column(String(100))  # source's raw category
    description: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list[str]] = mapped_column(default=list)
    published_at: Mapped[datetime | None]
    expires_at: Mapped[datetime | None]  # as the source states it; null = it doesn't say
    first_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    dedupe_key: Mapped[str] = mapped_column(String(800), index=True)
    # Enrichment: per-field provenance ("explicit" | "parsed" | "unknown") and derived facts.
    provenance: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    experience_years: Mapped[float | None]
    english_level: Mapped[str | None] = mapped_column(String(10))  # A1..C2, or "none"
    industry: Mapped[str | None] = mapped_column(String(100))
    description_is_full: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Lifecycle: closed after missing from 2+ runs; a repost links to its original.
    closed_at: Mapped[datetime | None]
    missed_runs: Mapped[int] = mapped_column(default=0, server_default="0")
    reposted_from: Mapped[int | None] = mapped_column(
        ForeignKey("vacancies.id", ondelete="SET NULL")
    )

    @validates("source")
    def _check_source(self, _key: str, value: str) -> str:
        return check_scraper_name(value)

    @validates("work_format", "english_level", "salary_period")
    def _check_choice(self, key: str, value: str | None) -> str | None:
        if value is not None and value not in _CHOICES[key]:
            raise ValueError(f"invalid {key} {value!r}; expected one of {sorted(_CHOICES[key])}")
        return value


class UserVacancyState(Base):
    """One user's status and notes for a vacancy. No row = `new`, no notes."""

    __tablename__ = "user_vacancy_state"
    __table_args__ = (Index("ix_user_vacancy_state_user_id_status", "user_id", "status"),)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    vacancy_id: Mapped[int] = mapped_column(
        ForeignKey("vacancies.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[Status] = mapped_column(_enum(Status), default=Status.new)
    notes: Mapped[str] = mapped_column(Text, default="")
    status_changed_at: Mapped[datetime | None]  # last status PATCH that changed it; null = never


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(50))  # scraper name: which scraper runs it
    name: Mapped[str] = mapped_column(String(100), unique=True)  # free label, e.g. "DOU Python"
    enabled: Mapped[bool] = mapped_column(default=True)
    config: Mapped[dict[str, Any]] = mapped_column(default=dict)
    last_run_at: Mapped[datetime | None]
    last_status: Mapped[str | None] = mapped_column(String(20))
    last_error: Mapped[str | None] = mapped_column(Text)

    @validates("kind")
    def _check_kind(self, _key: str, value: str) -> str:
        return check_scraper_name(value)


class FilterProfileRow(Base):
    """A stored `app.filters.profile.FilterProfile` (named *Row* to avoid the clash)."""

    __tablename__ = "filter_profiles"
    __table_args__ = (  # one active profile per user
        Index(
            "uq_filter_profiles_active",
            "user_id",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    profile: Mapped[dict[str, Any]] = mapped_column(default=dict)  # FilterProfile JSON
    notify: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=False)


class FilterDecision(Base):
    """The decision trace of one vacancy against one profile (`Decision` + bookkeeping)."""

    __tablename__ = "filter_decisions"

    vacancy_id: Mapped[int] = mapped_column(
        ForeignKey("vacancies.id", ondelete="CASCADE"), primary_key=True
    )
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("filter_profiles.id", ondelete="CASCADE"), primary_key=True
    )
    visible: Mapped[bool]  # False iff some hard filter returned MISMATCH
    score: Mapped[int]  # 0..100
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)  # FilterResult
    evaluated_at: Mapped[datetime] = mapped_column(default=utcnow)
    profile_version: Mapped[int]  # stale when the profile changes -> re-evaluate


class ScrapeRun(Base):
    __tablename__ = "scrape_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None]
    found_count: Mapped[int] = mapped_column(default=0)
    new_count: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
