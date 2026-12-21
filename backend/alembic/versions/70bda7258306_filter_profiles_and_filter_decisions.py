"""filter_profiles and filter_decisions

Revision ID: 70bda7258306
Revises: e106e929c738
Create Date: 2026-12-13 14:38:22.875052

ADR 0005 tables. Every saved_filters row is copied into filter_profiles (inactive). The
conversion follows docs/UI_DESIGN.md *Retired and changed params* and is written out here, not
imported from the app, so this migration stays frozen. `q`, `sources`, `status` and
`show_duplicates` have no FilterProfile field and are dropped (user decision, #4).
saved_filters itself is untouched; #16 drops it.
"""

import json
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "70bda7258306"
down_revision: str | Sequence[str] | None = "e106e929c738"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# FilterProfile literals at the time of this migration.
SENIORITY = ("intern", "junior", "middle", "senior", "lead", "principal")
EMPLOYMENT_TYPES = ("full-time", "part-time", "contract", "b2b", "freelance")


def to_profile(name: str, notify: bool, criteria: dict[str, Any]) -> dict[str, Any]:
    """saved_filters.criteria (old view filters) -> FilterProfile JSON."""
    c = criteria or {}
    p: dict[str, Any] = {"name": name, "notify": notify}
    if c.get("include"):
        p["must_have"] = {"keywords": list(c["include"]), "mode": "any"}
    if c.get("exclude"):
        p["exclude_keywords"] = list(c["exclude"])
    if c.get("exclude_companies"):
        p["company_blacklist"] = list(c["exclude_companies"])
    work_format: dict[str, Any] = {}
    if c.get("remote") is True:  # remote=false is dropped: it means "no work format filter"
        work_format.update(remote_ok=True, hybrid_ok=False, office_ok=False)
    if c.get("location"):
        work_format["my_locations"] = [c["location"]]
    if work_format:
        p["work_format"] = work_format
    if seniority := [s for s in c.get("seniority") or [] if s in SENIORITY]:
        p["seniority"] = seniority
    if types := [t for t in c.get("employment_type") or [] if t in EMPLOYMENT_TYPES]:
        p["employment_types"] = types
    if c.get("salary_min") is not None:
        p["salary"] = {"min": c["salary_min"]}
    if c.get("days"):
        p["max_age_days"] = c["days"]
    return p


def _criteria(raw: str | dict[str, Any] | None) -> dict[str, Any]:
    """psycopg returns a json column as a dict; other drivers as text."""
    return raw if isinstance(raw, dict) else json.loads(raw or "{}")


def upgrade() -> None:
    op.create_table(
        "filter_profiles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("profile", sa.JSON(), nullable=False),
        sa.Column("notify", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "filter_decisions",
        sa.Column("vacancy_id", sa.Integer(), nullable=False),
        sa.Column("profile_id", sa.Integer(), nullable=False),
        sa.Column("visible", sa.Boolean(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("results", sa.JSON(), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["profile_id"], ["filter_profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["vacancy_id"], ["vacancies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("vacancy_id", "profile_id"),
    )
    conn = op.get_bind()
    saved = conn.execute(sa.text("SELECT name, notify, criteria FROM saved_filters ORDER BY id"))
    rows = [
        {
            "name": name,
            "notify": bool(notify),
            "profile": json.dumps(to_profile(name, bool(notify), _criteria(criteria))),
        }
        for name, notify, criteria in saved
    ]
    if rows:
        conn.execute(
            sa.text(
                "INSERT INTO filter_profiles (name, profile, notify, is_active) "
                "VALUES (:name, :profile, :notify, false)"
            ),
            rows,
        )


def downgrade() -> None:
    op.drop_table("filter_decisions")
    op.drop_table("filter_profiles")
