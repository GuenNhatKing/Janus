"""add video moderation claims

Revision ID: a82d6f7c91b4
Revises: c9f4d82a71e6
Create Date: 2026-12-21 07:48:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a82d6f7c91b4"
down_revision: str | Sequence[str] | None = "c9f4d82a71e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "videos",
        sa.Column("claimed_by_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "videos",
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_videos_claimed_by_id_users"),
        "videos",
        "users",
        ["claimed_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_videos_claimed_by_id"),
        "videos",
        ["claimed_by_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_videos_claimed_by_id"), table_name="videos")
    op.drop_constraint(
        op.f("fk_videos_claimed_by_id_users"),
        "videos",
        type_="foreignkey",
    )
    op.drop_column("videos", "claimed_at")
    op.drop_column("videos", "claimed_by_id")
