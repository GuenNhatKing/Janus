"""add_super_admin_role_and_unique_index

Revision ID: 7b21c9d4e6a1
Revises: f3fc626176c8
Create Date: 2026-12-20 19:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7b21c9d4e6a1"
down_revision: str | Sequence[str] | None = "f3fc626176c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "users",
        "role",
        existing_type=sa.String(length=9),
        type_=sa.String(length=11),
        existing_nullable=False,
    )
    op.create_index(
        "uq_users_single_super_admin",
        "users",
        ["role"],
        unique=True,
        postgresql_where=sa.text("role = 'SUPER_ADMIN'"),
    )


def downgrade() -> None:
    op.drop_index("uq_users_single_super_admin", table_name="users")
    op.execute(
        sa.text("UPDATE users SET role = 'ADMIN' WHERE role = 'SUPER_ADMIN'")
    )
    op.alter_column(
        "users",
        "role",
        existing_type=sa.String(length=11),
        type_=sa.String(length=9),
        existing_nullable=False,
    )
