"""create user moderation actions

Revision ID: ab12cd34ef56
Revises: d7a4f19b2c61
Create Date: 2026-12-23

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "ab12cd34ef56"
down_revision: Union[str, Sequence[str], None] = "d7a4f19b2c61"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_moderation_actions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("moderator_id", sa.Uuid(), nullable=True),
        sa.Column(
            "action_type",
            sa.Enum(
                "VIDEO_REJECTED",
                "COMMENT_REMOVED",
                "WARNING",
                "SUSPENSION",
                name="user_moderation_action_type",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("video_id", sa.Uuid(), nullable=True),
        sa.Column("comment_id", sa.Uuid(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["comment_id"], ["video_comments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["moderator_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_id"], ["videos.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_user_moderation_actions_user_id", "user_moderation_actions", ["user_id"])
    op.create_index("ix_user_moderation_actions_moderator_id", "user_moderation_actions", ["moderator_id"])
    op.create_index("ix_user_moderation_actions_video_id", "user_moderation_actions", ["video_id"])
    op.create_index("ix_user_moderation_actions_comment_id", "user_moderation_actions", ["comment_id"])
    op.create_index(
        "ix_user_moderation_actions_user_created_at",
        "user_moderation_actions",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_user_moderation_actions_user_type_expires_at",
        "user_moderation_actions",
        ["user_id", "action_type", "expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_user_moderation_actions_user_type_expires_at", table_name="user_moderation_actions")
    op.drop_index("ix_user_moderation_actions_user_created_at", table_name="user_moderation_actions")
    op.drop_index("ix_user_moderation_actions_comment_id", table_name="user_moderation_actions")
    op.drop_index("ix_user_moderation_actions_video_id", table_name="user_moderation_actions")
    op.drop_index("ix_user_moderation_actions_moderator_id", table_name="user_moderation_actions")
    op.drop_index("ix_user_moderation_actions_user_id", table_name="user_moderation_actions")
    op.drop_table("user_moderation_actions")
