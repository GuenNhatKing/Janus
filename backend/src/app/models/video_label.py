from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.src.app.models.base import Base

if TYPE_CHECKING:
    from backend.src.app.models.label import Label
    from backend.src.app.models.video import Video


class VideoLabel(Base):
    __tablename__ = "video_labels"

    video_id: Mapped[UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"),
        primary_key=True,
    )
    label_id: Mapped[UUID] = mapped_column(
        ForeignKey("labels.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    # Quan hệ bảng
    video: Mapped[Video] = relationship(back_populates="video_labels")
    label: Mapped[Label] = relationship(back_populates="video_labels")
