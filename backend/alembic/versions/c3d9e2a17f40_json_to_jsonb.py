"""json columns become jsonb (ADR 0011 §6)

Revision ID: c3d9e2a17f40
Revises: f2f0a98d88b0
Create Date: 2026-12-21 13:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "c3d9e2a17f40"
down_revision: str | None = "f2f0a98d88b0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = [
    ("vacancies", "tags"),
    ("vacancies", "provenance"),
    ("sources", "config"),
    ("filter_profiles", "profile"),
    ("filter_decisions", "results"),
]


def upgrade() -> None:
    for table, column in COLUMNS:
        op.alter_column(table, column, type_=JSONB(), postgresql_using=f"{column}::jsonb")


def downgrade() -> None:
    for table, column in COLUMNS:
        op.alter_column(table, column, type_=sa.JSON(), postgresql_using=f"{column}::json")
