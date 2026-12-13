"""drop saved_filters

Revision ID: a7c3e1f05b2d
Revises: 70bda7258306
Create Date: 2026-12-14 00:00:00

70bda7258306 copied every saved filter into filter_profiles; /api/profiles replaces
/api/filters (#16). Downgrade recreates the table empty: profiles -> criteria loses data.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7c3e1f05b2d"
down_revision: str | Sequence[str] | None = "70bda7258306"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_table("saved_filters")


def downgrade() -> None:
    op.create_table(
        "saved_filters",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("criteria", sa.JSON(), nullable=False),
        sa.Column("notify", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
