from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import RefreshTokenFamilyStatus
from app.models.refresh_token_family import RefreshTokenFamily
from app.repositories.base import BaseRepository


class RefreshTokenFamilyRepository(BaseRepository[RefreshTokenFamily]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, RefreshTokenFamily)

    async def get_by_id_for_update(self, family_id: UUID) -> RefreshTokenFamily | None:
        stmt = (
            select(RefreshTokenFamily)
            .where(RefreshTokenFamily.id == family_id)
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def revoke_all_by_user(self, user_id: UUID, revoked_at: datetime) -> None:
        stmt = (
            update(RefreshTokenFamily)
            .where(
                RefreshTokenFamily.user_id == user_id,
                RefreshTokenFamily.status.is_(None),
            )
            .values(
                status=RefreshTokenFamilyStatus.REVOKED,
                revoked_at=revoked_at,
            )
        )
        await self.db.execute(stmt)
