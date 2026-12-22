"""make-video-size-bytes-nullable

Revision ID: d7a4f19b2c61
Revises: 4e78f7ab864c
Create Date: 2026-12-22

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7a4f19b2c61"
down_revision: Union[str, Sequence[str], None] = "4e78f7ab864c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "videos",
        "size_bytes",
        existing_type=sa.BigInteger(),
        nullable=True,
    )


def downgrade() -> None:
    op.execute("UPDATE videos SET size_bytes = 0 WHERE size_bytes IS NULL")
    op.alter_column(
        "videos",
        "size_bytes",
        existing_type=sa.BigInteger(),
        nullable=False,
    )
