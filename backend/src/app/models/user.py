from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import Boolean, Index, Integer, String, Text, text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import (
    DEFAULT_TOKEN_VERSION,
    DISPLAY_NAME_MAX_LENGTH,
    EMAIL_MAX_LENGTH,
    PASSWORD_HASH_MAX_LENGTH,
    URL_MAX_LENGTH,
    USERNAME_MAX_LENGTH,
)
from app.core.enums import UserRole
from app.models.base import Base, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.access_token_blacklist import AccessTokenBlacklist
    from app.models.moderation_review import ModerationReview
    from app.models.refresh_token_family import RefreshTokenFamily
    from app.models.user_follow import UserFollow
    from app.models.video import Video
    from app.models.video_appeal import VideoAppeal
    from app.models.video_bookmark import VideoBookmark
    from app.models.video_comment import VideoComment
    from app.models.video_comment_like import VideoCommentLike
    from app.models.video_comment_report import VideoCommentReport
    from app.models.video_like import VideoLike
    from app.models.video_report import VideoReport


class User(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "users"
    __table_args__ = (
        Index(
            "uq_users_single_super_admin",
            "role",
            unique=True,
            postgresql_where=text("role = 'SUPER_ADMIN'"),
            sqlite_where=text("role = 'SUPER_ADMIN'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(
        String(EMAIL_MAX_LENGTH), unique=True, index=True, nullable=False
    )
    username: Mapped[str] = mapped_column(
        String(USERNAME_MAX_LENGTH), unique=True, index=True, nullable=False
    )
    display_name: Mapped[str] = mapped_column(
        String(DISPLAY_NAME_MAX_LENGTH), nullable=False
    )
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(
        String(URL_MAX_LENGTH), nullable=True
    )
    pending_avatar_path: Mapped[str | None] = mapped_column(
        String(URL_MAX_LENGTH), nullable=True
    )

    # Phân quyền & Trạng thái
    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, name="user_role", native_enum=False),
        default=UserRole.USER,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_email_verified: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )

    # Bảo mật
    password_hash: Mapped[str | None] = mapped_column(
        String(PASSWORD_HASH_MAX_LENGTH), nullable=True
    )
    token_version: Mapped[int] = mapped_column(
        Integer,
        default=DEFAULT_TOKEN_VERSION,
        server_default=str(DEFAULT_TOKEN_VERSION),
        nullable=False,
    )

    # Quan hệ bảng
    videos: Mapped[list[Video]] = relationship(
        back_populates="owner",
        foreign_keys="Video.owner_id",
    )
    comments: Mapped[list[VideoComment]] = relationship(back_populates="author")
    likes: Mapped[list[VideoLike]] = relationship(back_populates="user")
    bookmarks: Mapped[list[VideoBookmark]] = relationship(back_populates="user")
    reports: Mapped[list[VideoReport]] = relationship(back_populates="reporter")
    comment_reports: Mapped[list[VideoCommentReport]] = relationship(
        back_populates="reporter",
    )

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
    access_token_blacklist_entries: Mapped[list[AccessTokenBlacklist]] = relationship(
        back_populates="user",
    )
    refresh_token_families: Mapped[list[RefreshTokenFamily]] = relationship(
        back_populates="user",
    )
