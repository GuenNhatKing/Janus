"""add active_outbox_event_id to video_jobs

Revision ID: b2c3d4e5f6a8
Revises: a1b2c3d4e5f7
Create Date: 2026-12-26

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b2c3d4e5f6a8"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "video_jobs",
        sa.Column("active_outbox_event_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        op.f("ix_video_jobs_active_outbox_event_id"),
        "video_jobs",
        ["active_outbox_event_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_video_jobs_active_outbox_event_id_outbox_events"),
        "video_jobs",
        "outbox_events",
        ["active_outbox_event_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_video_jobs_active_outbox_event_id_outbox_events"),
        "video_jobs",
        type_="foreignkey",
    )
    op.drop_index(
        op.f("ix_video_jobs_active_outbox_event_id"),
        table_name="video_jobs",
    )
    op.drop_column("video_jobs", "active_outbox_event_id")
