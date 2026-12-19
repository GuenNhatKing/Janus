from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.src.app.core.enums import AppealStatus
from backend.src.app.models.base import Base

if TYPE_CHECKING:
    from backend.src.app.models.user import User
    from backend.src.app.models.video import Video


class VideoAppeal(Base):
    __tablename__ = "video_appeals"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    # Video bị khiếu nại gỡ bỏ / từ chối
    video_id: Mapped[UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # Người gửi khiếu nại
    appellant_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # Trạng thái khiếu nại (OPEN -> APPROVED / REJECTED)
    status: Mapped[AppealStatus] = mapped_column(
        SAEnum(AppealStatus, name="appeal_status", native_enum=False),
        default=AppealStatus.OPEN,
        index=True,
        nullable=False,
    )

    # Nội dung giải trình của chủ video (Bắt buộc nhập để có căn cứ xem xét)
    detail: Mapped[str] = mapped_column(Text, nullable=False)

    # Kiểm duyệt viên xử lý khiếu nại (Ban đầu là None vì mới tạo đơn)
    moderator_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    # Lý do chấp thuận hoặc từ chối khiếu nại từ Moderator
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Thời điểm gửi khiếu nại
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Thời điểm Moderator ra quyết định
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # Quan hệ bảng
    video: Mapped[Video] = relationship(back_populates="appeals")

    appellant: Mapped[User] = relationship(
        back_populates="appeals",
        foreign_keys=[appellant_id],
    )

    moderator: Mapped[User | None] = relationship(
        back_populates="moderated_appeals",
        foreign_keys=[moderator_id],
    )
