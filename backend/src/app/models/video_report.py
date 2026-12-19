from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.src.app.core.enums import ReportStatus, VideoViolationType
from backend.src.app.models.base import Base

if TYPE_CHECKING:
    from backend.src.app.models.user import User
    from backend.src.app.models.video import Video


class VideoReport(Base):
    __tablename__ = "video_reports"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    # Video bị báo cáo
    video_id: Mapped[UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # Người gửi báo cáo (Dùng SET NULL để nếu user xóa tài khoản, báo cáo vi phạm vẫn được giữ lại để Admin xử lý)
    reporter_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    # Loại vi phạm
    violation_type: Mapped[VideoViolationType] = mapped_column(
        SAEnum(VideoViolationType, name="video_violation_type", native_enum=False),
        default=VideoViolationType.SEXUAL_OR_NUDITY,
        index=True,
        nullable=False,
    )

    # Mô tả chi tiết từ người báo cáo (Tùy chọn vì nhiều user chỉ bấm chọn loại vi phạm rồi gửi luôn)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Trạng thái xử lý báo cáo
    status: Mapped[ReportStatus] = mapped_column(
        SAEnum(ReportStatus, name="report_status", native_enum=False),
        default=ReportStatus.OPEN,
        index=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Ràng buộc chống spam: Mỗi người dùng chỉ được báo cáo 1 video tối đa 1 lần
    __table_args__ = (
        UniqueConstraint(
            "video_id", "reporter_id", name="uq_video_report_video_reporter"
        ),
    )

    # Quan hệ bảng
    video: Mapped[Video] = relationship(back_populates="reports")
    reporter: Mapped[User | None] = relationship(back_populates="reports")
