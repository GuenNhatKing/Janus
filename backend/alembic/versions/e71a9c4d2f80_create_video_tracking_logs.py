"""create video tracking logs

Revision ID: e71a9c4d2f80
Revises: cd34ef56ab78
Create Date: 2026-12-23

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e71a9c4d2f80"
down_revision: Union[str, Sequence[str], None] = "cd34ef56ab78"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "video_tracking_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("video_id", sa.Uuid(), nullable=True),
        sa.Column(
            "action_type",
            sa.Enum(
                "VIEW",
                "LIKE",
                "COMMENT",
                "FOLLOW",
                name="video_tracking_action_type",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("watch_time", sa.BigInteger(), nullable=False),
        sa.Column("replay_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_video_tracking_logs_user_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["video_id"],
            ["videos.id"],
            name="fk_video_tracking_logs_video_id_videos",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_video_tracking_logs"),
        sa.UniqueConstraint(
            "event_id",
            name="uq_video_tracking_logs_event_id",
        ),
    )
    op.create_index(
        "ix_video_tracking_logs_user_id",
        "video_tracking_logs",
        ["user_id"],
    )
    op.create_index(
        "ix_video_tracking_logs_video_id",
        "video_tracking_logs",
        ["video_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_video_tracking_logs_video_id", table_name="video_tracking_logs")
    op.drop_index("ix_video_tracking_logs_user_id", table_name="video_tracking_logs")
    op.drop_table("video_tracking_logs")
