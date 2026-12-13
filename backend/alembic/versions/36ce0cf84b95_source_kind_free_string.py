"""source kind as a free string

Revision ID: 36ce0cf84b95
Revises: dbefcfdb4289
Create Date: 2026-12-13 14:24:34.273306

`vacancies.source` and `sources.kind` drop the SourceKind enum; the app validates them against
the scraper registry instead. Stored values are unchanged.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "36ce0cf84b95"
down_revision: str | Sequence[str] | None = "dbefcfdb4289"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = (("sources", "kind"), ("vacancies", "source"))
_ENUM = sa.Enum("dou", "djinni", "linkedin", name="sourcekind", native_enum=False, length=20)


def upgrade() -> None:
    for table, column in _COLUMNS:
        with op.batch_alter_table(table) as batch_op:
            batch_op.alter_column(
                column, existing_type=_ENUM, type_=sa.String(length=50), existing_nullable=False
            )


def downgrade() -> None:
    for table, column in _COLUMNS:
        with op.batch_alter_table(table) as batch_op:
            batch_op.alter_column(
                column, existing_type=sa.String(length=50), type_=_ENUM, existing_nullable=False
            )
