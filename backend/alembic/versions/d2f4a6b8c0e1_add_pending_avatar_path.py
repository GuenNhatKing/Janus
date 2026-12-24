"""add pending avatar path

Revision ID: d2f4a6b8c0e1
Revises: c91b6e2a4f30
Create Date: 2026-12-24

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d2f4a6b8c0e1"
down_revision: Union[str, Sequence[str], None] = "c91b6e2a4f30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("pending_avatar_path", sa.String(length=2048), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "pending_avatar_path")
