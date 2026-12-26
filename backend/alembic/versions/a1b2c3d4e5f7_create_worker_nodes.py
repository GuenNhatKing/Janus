"""create worker_nodes table

Revision ID: a1b2c3d4e5f7
Revises: f3a8d1c2e9b4
Create Date: 2026-12-26

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f7"
down_revision: Union[str, Sequence[str], None] = "f3a8d1c2e9b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "worker_nodes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("instance_id", sa.String(length=255), nullable=False),
        sa.Column(
            "worker_type",
            sa.Enum(
                "DISPATCHER",
                "VIDEO_TRANSCODER",
                "NSFW_MODERATOR",
                "VIOLENCE_MODERATOR",
                "VIDEO_EMBEDDING",
                "WEB_WORKER",
                "EMAIL_WORKER",
                name="worker_type",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("hostname", sa.String(length=255), nullable=False),
        sa.Column("pid", sa.Integer(), nullable=False),
        sa.Column("queue_name", sa.String(length=120), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "IDLE",
                "BUSY",
                "OFFLINE",
                name="worker_status",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column(
            "active_jobs_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "max_jobs",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
        sa.Column(
            "processed_jobs_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column("current_job_id", sa.String(length=120), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_heartbeat_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_worker_nodes")),
        sa.UniqueConstraint(
            "instance_id",
            name=op.f("uq_worker_nodes_instance_id"),
        ),
    )
    op.create_index(
        op.f("ix_worker_nodes_worker_type"),
        "worker_nodes",
        ["worker_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_worker_nodes_status"),
        "worker_nodes",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_worker_nodes_last_heartbeat_at"),
        "worker_nodes",
        ["last_heartbeat_at"],
        unique=False,
    )
    op.create_index(
        "ix_worker_nodes_type_status",
        "worker_nodes",
        ["worker_type", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_worker_nodes_type_status", table_name="worker_nodes")
    op.drop_index(
        op.f("ix_worker_nodes_last_heartbeat_at"),
        table_name="worker_nodes",
    )
    op.drop_index(op.f("ix_worker_nodes_status"), table_name="worker_nodes")
    op.drop_index(op.f("ix_worker_nodes_worker_type"), table_name="worker_nodes")
    op.drop_table("worker_nodes")
