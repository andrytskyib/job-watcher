"""per-user vacancy state and filter profiles (ADR 0010 §1, §10)

Revision ID: e4b7c2d91a05
Revises: d1a5c70b3e23
Create Date: 2026-12-22 14:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e4b7c2d91a05"
down_revision: str | Sequence[str] | None = "d1a5c70b3e23"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ADMIN = "(SELECT min(id) FROM users WHERE role = 'admin')"
_TOUCHED = "(status <> 'new' OR notes <> '' OR status_changed_at IS NOT NULL)"


def upgrade() -> None:
    no_owner = sa.text(
        f"SELECT {_ADMIN} IS NULL AND (EXISTS (SELECT FROM filter_profiles) "  # noqa: S608
        f"OR EXISTS (SELECT FROM vacancies WHERE {_TOUCHED}))"
    )
    if op.get_bind().scalar(no_owner):
        raise RuntimeError(
            "statuses, notes and filter profiles need an owner: run `create-admin` first "
            "(make create-admin EMAIL=you@example.com), then migrate again"
        )
    op.create_table(
        "user_vacancy_state",
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "vacancy_id",
            sa.Integer(),
            sa.ForeignKey("vacancies.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("status_changed_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_user_vacancy_state_user_id_status", "user_vacancy_state", ["user_id", "status"]
    )
    op.execute(
        "INSERT INTO user_vacancy_state (user_id, vacancy_id, status, notes, status_changed_at) "
        f"SELECT {_ADMIN}, id, status, notes, status_changed_at "  # noqa: S608
        f"FROM vacancies WHERE {_TOUCHED}"
    )
    op.drop_index("ix_vacancies_status", table_name="vacancies")
    for name in ("status", "notes", "status_changed_at"):
        op.drop_column("vacancies", name)

    op.add_column("filter_profiles", sa.Column("user_id", sa.Integer(), nullable=True))
    op.execute(f"UPDATE filter_profiles SET user_id = {_ADMIN}")  # noqa: S608
    op.alter_column("filter_profiles", "user_id", nullable=False)
    op.create_foreign_key(
        "filter_profiles_user_id_fkey",
        "filter_profiles",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    # The API kept at most one active; nothing enforced it, and the index below would fail.
    op.execute(
        "UPDATE filter_profiles SET is_active = false WHERE is_active AND id <> "
        "(SELECT min(id) FROM filter_profiles WHERE is_active)"
    )
    op.create_index(
        "uq_filter_profiles_active",
        "filter_profiles",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )


def downgrade() -> None:
    """The first admin's state goes back; other users' states and profiles are lost."""
    op.drop_index("uq_filter_profiles_active", table_name="filter_profiles")
    op.execute(f"DELETE FROM filter_profiles WHERE user_id IS DISTINCT FROM {_ADMIN}")  # noqa: S608
    op.drop_constraint("filter_profiles_user_id_fkey", "filter_profiles", type_="foreignkey")
    op.drop_column("filter_profiles", "user_id")

    op.add_column(
        "vacancies", sa.Column("status", sa.String(20), nullable=False, server_default="new")
    )
    op.add_column("vacancies", sa.Column("notes", sa.Text(), nullable=False, server_default=""))
    op.add_column("vacancies", sa.Column("status_changed_at", sa.DateTime(), nullable=True))
    op.alter_column("vacancies", "status", server_default=None)
    op.alter_column("vacancies", "notes", server_default=None)
    op.execute(
        "UPDATE vacancies v SET status = s.status, notes = s.notes, "
        "status_changed_at = s.status_changed_at FROM user_vacancy_state s "
        f"WHERE s.vacancy_id = v.id AND s.user_id = {_ADMIN}"
    )
    op.create_index("ix_vacancies_status", "vacancies", ["status"])
    op.drop_table("user_vacancy_state")
