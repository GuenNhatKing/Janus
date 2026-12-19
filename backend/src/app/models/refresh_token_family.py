from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import RefreshTokenFamilyStatus
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.refresh_token import RefreshToken
    from app.models.user import User


class RefreshTokenFamily(Base):
    __tablename__ = "refresh_token_families"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    status: Mapped[RefreshTokenFamilyStatus | None] = mapped_column(
        SAEnum(
            RefreshTokenFamilyStatus,
            name="refresh_token_family_status",
            native_enum=False,
        ),
        default=None,
        nullable=True,
    )

    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=None,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Quan hệ bảng
    user: Mapped[User] = relationship(
        back_populates="refresh_token_families",
    )

    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        back_populates="family",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
