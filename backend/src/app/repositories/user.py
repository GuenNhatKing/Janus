from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, User)

    async def get_by_identifier(self, identifier: str) -> User | None:
        stmt = select(User).where(
            or_(User.email == identifier, User.username == identifier)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_email_for_update(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email).with_for_update()
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_id_for_update(self, user_id: UUID) -> User | None:
        stmt = select(User).where(User.id == user_id).with_for_update()
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
