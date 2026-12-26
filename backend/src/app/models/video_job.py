from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import DEFAULT_COUNT
from app.core.enums import JobName, JobStatus
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.video import Video


class VideoJob(Base):
    __tablename__ = "video_jobs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    # Khóa ngoại liên kết với video đang được xử lý
    video_id: Mapped[UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    job_name: Mapped[JobName] = mapped_column(
        SAEnum(JobName, name="job_name", native_enum=False),
        default=JobName.TRANSCODING,
        index=True,
        nullable=False,
    )
    status: Mapped[JobStatus] = mapped_column(
        SAEnum(JobStatus, name="job_status", native_enum=False),
        default=JobStatus.PENDING,
        index=True,
        nullable=False,
    )

    # Lưu chi tiết lỗi nếu job thất bại
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Số lần thử lại
    retry_count: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_COUNT, nullable=False
    )

    # Khóa phân quyền (fencing token) trỏ tới outbox event đang có hiệu lực
    active_outbox_event_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("outbox_events.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
        default=None,
    )

    # Các mốc thời gian vòng đời của Job
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Quan hệ bảng
    video: Mapped[Video] = relationship(back_populates="jobs")
