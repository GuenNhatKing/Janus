from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import TOKEN_JTI_MAX_LENGTH
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.user import User


class AccessTokenBlacklist(Base):
    __tablename__ = "access_token_blacklist"

    jti: Mapped[str] = mapped_column(
        String(TOKEN_JTI_MAX_LENGTH),
        primary_key=True,
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Quan hệ bảng
    user: Mapped[User] = relationship(
        back_populates="access_token_blacklist_entries",
    )
