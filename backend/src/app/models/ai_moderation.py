from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import AI_MODEL_VERSION_MAX_LENGTH
from app.core.enums import AIModerationCategory, AIModerationStatus
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.ai_moderation_evidence import AIModerationEvidence
    from app.models.video import Video


class AIModeration(Base):
    __tablename__ = "ai_moderations"
    __table_args__ = (
        CheckConstraint(
            "max_score IS NULL OR (max_score >= 0 AND max_score <= 1)",
            name="score_range",
        ),
        CheckConstraint(
            "review_threshold >= 0 AND review_threshold < block_threshold "
            "AND block_threshold <= 1",
            name="threshold_range",
        ),
        CheckConstraint(
            "(status IN ('PENDING', 'RUNNING', 'FAILED') AND max_score IS NULL) "
            "OR (status IN ('ALLOW', 'REVIEW', 'BLOCK') AND max_score IS NOT NULL)",
            name="status_score_consistency",
        ),
        UniqueConstraint(
            "video_id",
            "category",
            "model_version",
            name="uq_ai_moderations_video_category_model_version",
        ),
        Index(
            "ix_ai_moderations_video_category_created_at",
            "video_id",
            "category",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    video_id: Mapped[UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"),
        nullable=False,
    )
    category: Mapped[AIModerationCategory] = mapped_column(
        SAEnum(
            AIModerationCategory,
            name="ai_moderation_category",
            native_enum=False,
        ),
        nullable=False,
    )
    status: Mapped[AIModerationStatus] = mapped_column(
        SAEnum(
            AIModerationStatus,
            name="ai_moderation_status",
            native_enum=False,
        ),
        default=AIModerationStatus.PENDING,
        nullable=False,
    )
    max_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    review_threshold: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    block_threshold: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    model_version: Mapped[str] = mapped_column(
        String(AI_MODEL_VERSION_MAX_LENGTH),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    video: Mapped[Video] = relationship(back_populates="ai_moderations")
    evidences: Mapped[list[AIModerationEvidence]] = relationship(
        back_populates="ai_moderation",
        cascade="all, delete-orphan",
    )
