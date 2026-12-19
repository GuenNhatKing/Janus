from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import LABEL_NAME_MAX_LENGTH, LABEL_SLUG_MAX_LENGTH
from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.video_label import VideoLabel


class Label(Base, TimestampMixin):
    __tablename__ = "labels"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(
        String(LABEL_NAME_MAX_LENGTH), unique=True, index=True, nullable=False
    )
    slug: Mapped[str] = mapped_column(
        String(LABEL_SLUG_MAX_LENGTH), unique=True, index=True, nullable=False
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Quan hệ bảng
    video_labels: Mapped[list[VideoLabel]] = relationship(
        back_populates="label",
    )
