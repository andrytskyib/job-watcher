"""work_format, enrichment and lifecycle columns

Revision ID: e106e929c738
Revises: 36ce0cf84b95
Create Date: 2026-12-13 14:35:00

ADR 0005: `work_format` (remote|hybrid|office|null) replaces `is_remote`. `is_remote = false`
used to mean "unknown", so only true maps to 'remote'; false becomes null.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e106e929c738"
down_revision: str | Sequence[str] | None = "36ce0cf84b95"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FK = "fk_vacancies_reposted_from_vacancies"


def upgrade() -> None:
    with op.batch_alter_table("vacancies") as batch_op:
        batch_op.add_column(sa.Column("work_format", sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column("provenance", sa.JSON(), server_default="{}", nullable=False))
        batch_op.add_column(sa.Column("experience_years", sa.Double(), nullable=True))
        batch_op.add_column(sa.Column("english_level", sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column("industry", sa.String(length=100), nullable=True))
        batch_op.add_column(
            sa.Column(
                "description_is_full", sa.Boolean(), server_default=sa.false(), nullable=False
            )
        )
        batch_op.add_column(sa.Column("closed_at", sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column("missed_runs", sa.Integer(), server_default="0", nullable=False)
        )
        batch_op.add_column(sa.Column("reposted_from", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(FK, "vacancies", ["reposted_from"], ["id"], ondelete="SET NULL")
    op.execute("UPDATE vacancies SET work_format = 'remote' WHERE is_remote")
    with op.batch_alter_table("vacancies") as batch_op:
        batch_op.drop_column("is_remote")


def downgrade() -> None:
    with op.batch_alter_table("vacancies") as batch_op:
        batch_op.add_column(
            sa.Column("is_remote", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
    # hybrid/office/unknown all collapse to false, as before.
    op.execute("UPDATE vacancies SET is_remote = COALESCE(work_format = 'remote', false)")
    with op.batch_alter_table("vacancies") as batch_op:
        batch_op.alter_column("is_remote", existing_type=sa.Boolean(), server_default=None)
        batch_op.drop_constraint(FK, type_="foreignkey")
        for column in (
            "reposted_from",
            "missed_runs",
            "closed_at",
            "description_is_full",
            "industry",
            "english_level",
            "experience_years",
            "provenance",
            "work_format",
        ):
            batch_op.drop_column(column)
