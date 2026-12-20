"""vacancy status_changed_at

Revision ID: f2f0a98d88b0
Revises: b4d2f6a8c901
Create Date: 2026-12-20 21:58:51

When a vacancy's status last changed (#17), for the pipeline card's "saved 2 d ago". Existing
rows stay null: the UI shows no age rather than a guessed one.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2f0a98d88b0"
down_revision: str | Sequence[str] | None = "b4d2f6a8c901"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("vacancies") as batch:
        batch.add_column(sa.Column("status_changed_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("vacancies") as batch:
        batch.drop_column("status_changed_at")
