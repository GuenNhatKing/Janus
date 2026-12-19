from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.src.app.core.enums import ModerationStatus
from backend.src.app.models.base import Base

if TYPE_CHECKING:
    from backend.src.app.models.user import User
    from backend.src.app.models.video import Video


class ModerationReview(Base):
    __tablename__ = "moderation_reviews"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    # Video được kiểm duyệt
    video_id: Mapped[UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # Người kiểm duyệt (Dùng SET NULL để nếu bị xóa tài khoản thì vẫn giữ được lịch sử duyệt)
    moderator_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    # Trạng thái duyệt
    status: Mapped[ModerationStatus] = mapped_column(
        SAEnum(ModerationStatus, name="moderation_status", native_enum=False),
        default=ModerationStatus.APPROVE,
        index=True,
        nullable=False,
    )

    # Lý do từ chối
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Thời điểm thực hiện kiểm duyệt
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    # Quan hệ bảng
    video: Mapped[Video] = relationship(back_populates="moderation_reviews")

    moderator: Mapped[User | None] = relationship(
        back_populates="moderated_reviews",
    )
