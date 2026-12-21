from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import ReportStatus, VideoViolationType
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.video_comment import VideoComment


class VideoCommentReport(Base):
    __tablename__ = "video_comment_reports"
    __table_args__ = (
        UniqueConstraint(
            "comment_id",
            "reporter_id",
            name="uq_video_comment_report_comment_reporter",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    comment_id: Mapped[UUID] = mapped_column(
        ForeignKey("video_comments.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    reporter_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    violation_type: Mapped[VideoViolationType] = mapped_column(
        SAEnum(VideoViolationType, name="video_violation_type", native_enum=False),
        index=True,
        nullable=False,
    )
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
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

    comment: Mapped[VideoComment] = relationship(back_populates="reports")
    reporter: Mapped[User | None] = relationship(back_populates="comment_reports")
