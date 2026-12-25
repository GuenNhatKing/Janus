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
    VIDEO_CAPTION_MAX_LENGTH,
)
from app.core.enums import VideoStatus, VideoVisibility
from app.models.base import Base, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.ai_moderation import AIModeration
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

    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    claimed_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    thumbnail_path: Mapped[str | None] = mapped_column(
        String(STORAGE_PATH_MAX_LENGTH), nullable=True
    )
    pending_thumbnail_path: Mapped[str | None] = mapped_column(
        String(STORAGE_PATH_MAX_LENGTH), nullable=True
    )
    hls_master_path: Mapped[str | None] = mapped_column(
        String(STORAGE_PATH_MAX_LENGTH), nullable=True
    )
    storage_path: Mapped[str] = mapped_column(
        String(STORAGE_PATH_MAX_LENGTH), nullable=False
    )
    mime_type: Mapped[str] = mapped_column(String(MIME_TYPE_MAX_LENGTH), nullable=False)

    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    video_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)

    caption: Mapped[str | None] = mapped_column(
        String(VIDEO_CAPTION_MAX_LENGTH), nullable=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    visibility: Mapped[VideoVisibility] = mapped_column(
        SAEnum(VideoVisibility, name="video_visibility", native_enum=False),
        default=VideoVisibility.PUBLIC,
        index=True,
        nullable=False,
    )
    allow_comments: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    status: Mapped[VideoStatus] = mapped_column(
        SAEnum(VideoStatus, name="video_status", native_enum=False),
        default=VideoStatus.UPLOADING,
        index=True,
        nullable=False,
    )

    view_count: Mapped[int] = mapped_column(
        BigInteger, default=DEFAULT_COUNT, nullable=False
    )
    like_count: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_COUNT, nullable=False
    )
    comment_count: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_COUNT, nullable=False
    )

    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=True,
    )

    owner: Mapped[User] = relationship(
        back_populates="videos",
        foreign_keys=[owner_id],
    )
    claimed_by: Mapped[User | None] = relationship(
        foreign_keys=[claimed_by_id],
    )

    jobs: Mapped[list[VideoJob]] = relationship(back_populates="video")
    comments: Mapped[list[VideoComment]] = relationship(back_populates="video")
    likes: Mapped[list[VideoLike]] = relationship(back_populates="video")
    bookmarks: Mapped[list[VideoBookmark]] = relationship(back_populates="video")

    reports: Mapped[list[VideoReport]] = relationship(back_populates="video")
    appeals: Mapped[list[VideoAppeal]] = relationship(back_populates="video")

    moderation_reviews: Mapped[list[ModerationReview]] = relationship(
        back_populates="video",
    )
    ai_moderations: Mapped[list[AIModeration]] = relationship(
        back_populates="video",
    )

    video_labels: Mapped[list[VideoLabel]] = relationship(
        back_populates="video",
    )
