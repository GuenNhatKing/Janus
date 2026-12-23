from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import UserModerationActionType
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.user import User


class UserModerationAction(Base):
    __tablename__ = "user_moderation_actions"
    __table_args__ = (
        Index("ix_user_moderation_actions_user_created_at", "user_id", "created_at"),
        Index(
            "ix_user_moderation_actions_user_type_expires_at",
            "user_id",
            "action_type",
            "expires_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    moderator_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    action_type: Mapped[UserModerationActionType] = mapped_column(
        SAEnum(
            UserModerationActionType,
            name="user_moderation_action_type",
            native_enum=False,
        ),
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    video_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("videos.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    comment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("video_comments.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    moderator: Mapped[User | None] = relationship(foreign_keys=[moderator_id])
