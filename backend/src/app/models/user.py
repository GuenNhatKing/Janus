from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import Boolean, Enum, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.src.app.core.enums import UserRole
from backend.src.app.models.base import Base, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from backend.src.app.models.moderation_review import ModerationReview
    from backend.src.app.models.user_follow import UserFollow
    from backend.src.app.models.video import Video
    from backend.src.app.models.video_appeal import VideoAppeal
    from backend.src.app.models.video_bookmark import VideoBookmark
    from backend.src.app.models.video_comment import VideoComment
    from backend.src.app.models.video_comment_like import VideoCommentLike
    from backend.src.app.models.video_like import VideoLike
    from backend.src.app.models.video_report import VideoReport


class User(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "users"  # Đổi tên vì có thể trùng với user trong pg

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(
        String(320), unique=True, index=True, nullable=False
    )
    username: Mapped[str] = mapped_column(
        String(50), unique=True, index=True, nullable=False
    )
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)

    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)

    # Phân quyền & Trạng thái
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", native_enum=False),
        default=UserRole.USER,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Bảo mật
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    token_version: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )

    # Quan hệ bảng
    videos: Mapped[list[Video]] = relationship(back_populates="owner")

    comments: Mapped[list[VideoComment]] = relationship(back_populates="author")
    likes: Mapped[list[VideoLike]] = relationship(back_populates="user")
    bookmarks: Mapped[list[VideoBookmark]] = relationship(back_populates="user")

    reports: Mapped[list[VideoReport]] = relationship(back_populates="reporter")

    appeals: Mapped[list[VideoAppeal]] = relationship(
        back_populates="appellant",
        foreign_keys="[VideoAppeal.appellant_id]",
    )

    moderated_appeals: Mapped[list[VideoAppeal]] = relationship(
        back_populates="moderator",
        foreign_keys="[VideoAppeal.moderator_id]",
    )

    moderated_reviews: Mapped[list[ModerationReview]] = relationship(
        back_populates="moderator",
        foreign_keys="[ModerationReview.moderator_id]",
    )

    # Theo dõi người khác
    following_links: Mapped[list[UserFollow]] = relationship(
        back_populates="follower",
        foreign_keys="[UserFollow.follower_id]",
    )

    # Được người khác theo dõi
    follower_links: Mapped[list[UserFollow]] = relationship(
        back_populates="following",
        foreign_keys="[UserFollow.following_id]",
    )

    comment_likes: Mapped[list[VideoCommentLike]] = relationship(
        back_populates="author",
    )
