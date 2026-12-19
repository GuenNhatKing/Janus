from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.src.app.models.base import Base

if TYPE_CHECKING:
    from backend.src.app.models.user import User


class UserFollow(Base):
    __tablename__ = "user_follows"

    # Người đi theo dõi
    follower_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )

    # Người được theo dõi
    following_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Quan hệ bảng
    follower: Mapped[User] = relationship(
        back_populates="following_links",
        foreign_keys=[follower_id],
    )

    following: Mapped[User] = relationship(
        back_populates="follower_links",
        foreign_keys=[following_id],
    )
