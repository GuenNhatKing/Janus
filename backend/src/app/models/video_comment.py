from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.app.models.base import Base, SoftDeleteMixin, TimestampMixin


class VideoComment(Base, TimestampMixin, SoftDeleteMixin):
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
    like_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reply_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
