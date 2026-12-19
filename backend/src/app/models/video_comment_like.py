from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.src.app.models.base import Base

if TYPE_CHECKING:
    from backend.src.app.models.user import User
    from backend.src.app.models.video_comment import VideoComment


class VideoCommentLike(Base):
    __tablename__ = "video_comment_likes"

    comment_id: Mapped[UUID] = mapped_column(
        ForeignKey("video_comments.id", ondelete="CASCADE"),
        primary_key=True,
    )
    author_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Quan hệ bảng
    comment: Mapped[VideoComment] = relationship(back_populates="likes")
    author: Mapped[User] = relationship(back_populates="comment_likes")
