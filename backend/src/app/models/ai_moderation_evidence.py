from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.ai_moderation import AIModeration


class AIModerationEvidence(Base):
    __tablename__ = "ai_moderation_evidences"
    __table_args__ = (
        CheckConstraint(
            "start_time_ms >= 0",
            name="start_time_non_negative",
        ),
        CheckConstraint(
            "end_time_ms >= start_time_ms",
            name="valid_time_range",
        ),
        CheckConstraint(
            "max_score >= 0 AND max_score <= 1",
            name="score_range",
        ),
        Index(
            "ix_ai_moderation_evidences_moderation_start_time",
            "ai_moderation_id",
            "start_time_ms",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    ai_moderation_id: Mapped[UUID] = mapped_column(
        ForeignKey("ai_moderations.id", ondelete="CASCADE"),
        nullable=False,
    )
    start_time_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    end_time_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    max_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)

    ai_moderation: Mapped[AIModeration] = relationship(back_populates="evidences")
