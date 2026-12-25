"""add notifications and pending image moderation paths

Revision ID: f3a8d1c2e9b4
Revises: c91b6e2a4f30
Create Date: 2026-12-25

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f3a8d1c2e9b4"
down_revision: Union[str, Sequence[str], None] = "c91b6e2a4f30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("pending_avatar_path", sa.String(length=2048), nullable=True),
    )
    op.add_column(
        "videos",
        sa.Column("pending_thumbnail_path", sa.String(length=1024), nullable=True),
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recipient_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("actor_count", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "category",
            sa.Enum(
                "VIDEO_STATUS",
                "IMAGE_MODERATION",
                "APPEAL",
                "MODERATION_AND_VIOLATION",
                "SOCIAL",
                name="notification_category",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column(
            "type",
            sa.Enum(
                "VIDEO_PUBLISHED",
                "VIDEO_PENDING_REVIEW",
                "VIDEO_REJECTED",
                "VIDEO_FAILED",
                "THUMBNAIL_APPROVED",
                "THUMBNAIL_REJECTED",
                "AVATAR_APPROVED",
                "AVATAR_REJECTED",
                "APPEAL_APPROVED",
                "APPEAL_REJECTED",
                "COMMENT_REMOVED",
                "USER_WARNED",
                "USER_SUSPENDED",
                "VIDEO_DELETED",
                "NEW_FOLLOWER",
                "VIDEO_COMMENTED",
                "COMMENT_REPLIED",
                "VIDEO_LIKED",
                "COMMENT_LIKED",
                name="notification_type",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("video_id", sa.Uuid(), nullable=True),
        sa.Column("comment_id", sa.Uuid(), nullable=True),
        sa.Column("appeal_id", sa.Uuid(), nullable=True),
        sa.Column("aggregation_key", sa.String(length=160), nullable=True),
        sa.Column(
            "payload",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=True,
        ),
        sa.Column("is_read", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name=op.f("fk_notifications_actor_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["appeal_id"],
            ["video_appeals.id"],
            name=op.f("fk_notifications_appeal_id_video_appeals"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["comment_id"],
            ["video_comments.id"],
            name=op.f("fk_notifications_comment_id_video_comments"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["recipient_id"],
            ["users.id"],
            name=op.f("fk_notifications_recipient_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["video_id"],
            ["videos.id"],
            name=op.f("fk_notifications_video_id_videos"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
        sa.UniqueConstraint(
            "recipient_id",
            "aggregation_key",
            name="uq_notifications_recipient_aggregation_key",
        ),
    )
    op.create_index(
        op.f("ix_notifications_actor_id"),
        "notifications",
        ["actor_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notifications_appeal_id"),
        "notifications",
        ["appeal_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notifications_comment_id"),
        "notifications",
        ["comment_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notifications_recipient_id"),
        "notifications",
        ["recipient_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notifications_video_id"),
        "notifications",
        ["video_id"],
        unique=False,
    )
    op.create_index(
        "ix_notifications_recipient_category_updated_at",
        "notifications",
        ["recipient_id", "category", "updated_at"],
        unique=False,
    )
    op.create_index(
        "ix_notifications_recipient_read_updated_at",
        "notifications",
        ["recipient_id", "is_read", "updated_at"],
        unique=False,
    )
    op.create_index(
        "ix_notifications_recipient_updated_at",
        "notifications",
        ["recipient_id", "updated_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notifications_recipient_updated_at",
        table_name="notifications",
    )
    op.drop_index(
        "ix_notifications_recipient_read_updated_at",
        table_name="notifications",
    )
    op.drop_index(
        "ix_notifications_recipient_category_updated_at",
        table_name="notifications",
    )
    op.drop_index(op.f("ix_notifications_video_id"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_recipient_id"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_comment_id"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_appeal_id"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_actor_id"), table_name="notifications")
    op.drop_table("notifications")
    op.drop_column("videos", "pending_thumbnail_path")
    op.drop_column("users", "pending_avatar_path")
