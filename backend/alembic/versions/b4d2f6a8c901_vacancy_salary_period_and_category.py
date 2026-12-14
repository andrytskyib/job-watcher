"""vacancy salary_period and category

Revision ID: b4d2f6a8c901
Revises: a7c3e1f05b2d
Create Date: 2026-12-14 00:00:00

The list is evaluated from stored rows (ADR 0007): without the period an hourly salary reads as
monthly and is dropped. Existing rows stay null: null period = monthly, null category = UNKNOWN.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b4d2f6a8c901"
down_revision: str | Sequence[str] | None = "a7c3e1f05b2d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("vacancies") as batch:
        batch.add_column(sa.Column("salary_period", sa.String(length=10), nullable=True))
        batch.add_column(sa.Column("category", sa.String(length=100), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("vacancies") as batch:
        batch.drop_column("category")
        batch.drop_column("salary_period")
