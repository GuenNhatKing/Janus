from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.src.app.core.enums import VideoStatus, VideoVisibility
from backend.src.app.models.base import Base, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from backend.src.app.models.moderation_review import ModerationReview
    from backend.src.app.models.user import User
    from backend.src.app.models.video_appeal import VideoAppeal
    from backend.src.app.models.video_bookmark import VideoBookmark
    from backend.src.app.models.video_comment import VideoComment
    from backend.src.app.models.video_job import VideoJob
    from backend.src.app.models.video_label import VideoLabel
    from backend.src.app.models.video_like import VideoLike
    from backend.src.app.models.video_report import VideoReport


class Video(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "videos"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    # Khóa ngoại liên kết với bảng users
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # Đường dẫn lưu trữ & Media (cho phép None vì lúc mới tạo record video có thể chưa upload/xử lý xong)
    thumbnail_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    hls_master_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)

    # Thông số kỹ thuật của video
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    video_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Nội dung hiển thị
    caption: Mapped[str | None] = mapped_column(String(300), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Cấu hình
    visibility: Mapped[VideoVisibility] = mapped_column(
        Enum(VideoVisibility, name="video_visibility", native_enum=False),
        default=VideoVisibility.PUBLIC,
        index=True,
        nullable=False,
    )
    allow_comments: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Trạng thái xử lý
    status: Mapped[VideoStatus] = mapped_column(
        Enum(VideoStatus, name="video_status", native_enum=False),
        default=VideoStatus.PROCESSING,
        index=True,
        nullable=False,
    )

    # Chỉ số tương tác
    view_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    like_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    comment_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Thời điểm xuất bản chính thức
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=True,
    )

    # Quan hệ bảng
    owner: Mapped[User] = relationship(back_populates="videos")

    jobs: Mapped[list[VideoJob]] = relationship(back_populates="video")
    comments: Mapped[list[VideoComment]] = relationship(back_populates="video")
    likes: Mapped[list[VideoLike]] = relationship(back_populates="video")
    bookmarks: Mapped[list[VideoBookmark]] = relationship(back_populates="video")

    reports: Mapped[list[VideoReport]] = relationship(back_populates="video")
    appeals: Mapped[list[VideoAppeal]] = relationship(back_populates="video")

    moderation_reviews: Mapped[list[ModerationReview]] = relationship(
        back_populates="video",
    )

    video_labels: Mapped[list[VideoLabel]] = relationship(
        back_populates="video",
    )
