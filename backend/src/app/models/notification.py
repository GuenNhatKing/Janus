from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import (
    NOTIFICATION_AGGREGATION_KEY_MAX_LENGTH,
    NOTIFICATION_TITLE_MAX_LENGTH,
)
from app.core.enums import NotificationCategory, NotificationType
from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User


class Notification(Base, TimestampMixin):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint(
            "recipient_id",
            "aggregation_key",
            name="uq_notifications_recipient_aggregation_key",
        ),
        Index(
            "ix_notifications_recipient_updated_at",
            "recipient_id",
            "updated_at",
        ),
        Index(
            "ix_notifications_recipient_read_updated_at",
            "recipient_id",
            "is_read",
            "updated_at",
        ),
        Index(
            "ix_notifications_recipient_category_updated_at",
            "recipient_id",
            "category",
            "updated_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    recipient_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    actor_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    actor_count: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default="1",
        nullable=False,
    )
    category: Mapped[NotificationCategory] = mapped_column(
        SAEnum(
            NotificationCategory,
            name="notification_category",
            native_enum=False,
        ),
        nullable=False,
    )
    type: Mapped[NotificationType] = mapped_column(
        SAEnum(
            NotificationType,
            name="notification_type",
            native_enum=False,
        ),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(
        String(NOTIFICATION_TITLE_MAX_LENGTH),
        nullable=False,
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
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
    appeal_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("video_appeals.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    aggregation_key: Mapped[str | None] = mapped_column(
        String(NOTIFICATION_AGGREGATION_KEY_MAX_LENGTH),
        nullable=True,
    )
    payload: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )
    is_read: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        nullable=False,
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    recipient: Mapped[User] = relationship(foreign_keys=[recipient_id])
    actor: Mapped[User | None] = relationship(foreign_keys=[actor_id])
