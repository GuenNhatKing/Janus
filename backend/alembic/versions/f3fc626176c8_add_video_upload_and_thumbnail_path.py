"""add_video_upload_and_thumbnail_path

Revision ID: f3fc626176c8
Revises: 92d6523cf0ec
Create Date: 2026-12-20 14:40:34.419024

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f3fc626176c8'
down_revision: Union[str, Sequence[str], None] = '92d6523cf0ec'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
