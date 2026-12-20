from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.label import Label
from app.repositories.base import BaseRepository


class LabelRepository(BaseRepository[Label]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, Label)

    async def get_by_ids(self, label_ids: list[UUID]) -> list[Label]:
        if not label_ids:
            return []

        stmt = select(Label).where(Label.id.in_(label_ids))
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
