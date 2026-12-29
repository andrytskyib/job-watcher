"""vacancies.expires_at: the expiry date a source states (ADR 0005, decision 15)

Revision ID: a7c3e85d1f42
Revises: f3a9d1c6e820
Create Date: 2026-12-29 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a7c3e85d1f42"
down_revision: str | Sequence[str] | None = "f3a9d1c6e820"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("vacancies", sa.Column("expires_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("vacancies", "expires_at")
