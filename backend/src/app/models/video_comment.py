from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import DEFAULT_COUNT
from app.models.base import Base, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.video import Video
    from app.models.video_comment_like import VideoCommentLike
    from app.models.video_comment_report import VideoCommentReport


class VideoComment(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "video_comments"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    # Video chứa bình luận
    video_id: Mapped[UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # Người viết bình luận
    author_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # Khóa ngoại tự tham chiếu (NULL = bình luận gốc, có UUID = trả lời bình luận gốc đó)
    parent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("video_comments.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )

    content: Mapped[str] = mapped_column(Text, nullable=False)

    # Chỉ số tương tác
    like_count: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_COUNT, nullable=False
    )
    reply_count: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_COUNT, nullable=False
    )

    # Quan hệ bảng
    video: Mapped[Video] = relationship(back_populates="comments")
    author: Mapped[User] = relationship(back_populates="comments")

    parent: Mapped[VideoComment | None] = relationship(
        back_populates="replies",
        remote_side=[id],
    )

    replies: Mapped[list[VideoComment]] = relationship(
        back_populates="parent",
    )

    likes: Mapped[list[VideoCommentLike]] = relationship(
        back_populates="comment",
    )
    reports: Mapped[list[VideoCommentReport]] = relationship(
        back_populates="comment",
    )
