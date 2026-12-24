from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    UniqueConstraint,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import VideoTrackingActionType
from app.models.base import Base


class VideoTrackingLog(Base):
    __tablename__ = "video_tracking_logs"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_video_tracking_logs_event_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(nullable=False)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    video_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("videos.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    action_type: Mapped[VideoTrackingActionType] = mapped_column(
        SAEnum(
            VideoTrackingActionType,
            name="video_tracking_action_type",
            native_enum=False,
        ),
        nullable=False,
    )
    watch_time: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    replay_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
