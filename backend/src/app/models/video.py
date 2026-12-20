from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import (
    DEFAULT_COUNT,
    MIME_TYPE_MAX_LENGTH,
    STORAGE_PATH_MAX_LENGTH,
    URL_MAX_LENGTH,
    VIDEO_CAPTION_MAX_LENGTH,
)
from app.core.enums import VideoStatus, VideoVisibility
from app.models.base import Base, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.moderation_review import ModerationReview
    from app.models.user import User
    from app.models.video_appeal import VideoAppeal
    from app.models.video_bookmark import VideoBookmark
    from app.models.video_comment import VideoComment
    from app.models.video_job import VideoJob
    from app.models.video_label import VideoLabel
    from app.models.video_like import VideoLike
    from app.models.video_report import VideoReport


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
    thumbnail_url: Mapped[str | None] = mapped_column(
        String(URL_MAX_LENGTH), nullable=True
    )
    hls_master_path: Mapped[str | None] = mapped_column(
        String(STORAGE_PATH_MAX_LENGTH), nullable=True
    )
    storage_path: Mapped[str] = mapped_column(
        String(STORAGE_PATH_MAX_LENGTH), nullable=False
    )
    mime_type: Mapped[str] = mapped_column(
        String(MIME_TYPE_MAX_LENGTH), nullable=False
    )

    # Thông số kỹ thuật của video
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    video_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Nội dung hiển thị
    caption: Mapped[str | None] = mapped_column(
        String(VIDEO_CAPTION_MAX_LENGTH), nullable=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Cấu hình
    visibility: Mapped[VideoVisibility] = mapped_column(
        SAEnum(VideoVisibility, name="video_visibility", native_enum=False),
        default=VideoVisibility.PUBLIC,
        index=True,
        nullable=False,
    )
    allow_comments: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Trạng thái xử lý
    status: Mapped[VideoStatus] = mapped_column(
        SAEnum(VideoStatus, name="video_status", native_enum=False),
        default=VideoStatus.PROCESSING,
        index=True,
        nullable=False,
    )

    # Chỉ số tương tác
    view_count: Mapped[int] = mapped_column(
        BigInteger, default=DEFAULT_COUNT, nullable=False
    )
    like_count: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_COUNT, nullable=False
    )
    comment_count: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_COUNT, nullable=False
    )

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
