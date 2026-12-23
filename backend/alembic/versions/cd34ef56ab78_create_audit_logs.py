"""create audit logs

Revision ID: cd34ef56ab78
Revises: ab12cd34ef56
Create Date: 2026-12-23

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "cd34ef56ab78"
down_revision: Union[str, Sequence[str], None] = "ab12cd34ef56"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("actor_role", sa.Enum(
            "USER",
            "MODERATOR",
            "ADMIN",
            "SUPER_ADMIN",
            name="audit_actor_role",
            native_enum=False,
        ), nullable=False),
        sa.Column("actor_username", sa.String(length=50), nullable=False),
        sa.Column("action", sa.Enum(
            "VIDEO_CLAIMED",
            "VIDEO_RELEASED",
            "VIDEO_APPROVED",
            "VIDEO_REJECTED",
            "COMMENT_REMOVED",
            "VIDEO_REPORT_RESOLVED",
            "VIDEO_REPORT_DISMISSED",
            "APPEAL_APPROVED",
            "APPEAL_REJECTED",
            "USER_WARNED",
            "USER_SUSPENDED",
            "USER_UPDATED",
            "USER_DELETED",
            "VIDEO_DELETED",
            "JOB_RETRIED",
            "LABEL_CREATED",
            "LABEL_UPDATED",
            "LABEL_DELETED",
            name="audit_action",
            native_enum=False,
        ), nullable=False),
        sa.Column("target_type", sa.Enum(
            "USER",
            "VIDEO",
            "VIDEO_COMMENT",
            "VIDEO_REPORT",
            "VIDEO_APPEAL",
            "VIDEO_JOB",
            "LABEL",
            name="audit_target_type",
            native_enum=False,
        ), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])
    op.create_index(
        "ix_audit_logs_actor_created_at",
        "audit_logs",
        ["actor_id", "created_at"],
    )
    op.create_index(
        "ix_audit_logs_action_created_at",
        "audit_logs",
        ["action", "created_at"],
    )
    op.create_index(
        "ix_audit_logs_target_created_at",
        "audit_logs",
        ["target_type", "target_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_audit_logs_target_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_action_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_table("audit_logs")
