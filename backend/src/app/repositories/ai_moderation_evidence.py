from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_moderation_evidence import AIModerationEvidence
from app.repositories.base import BaseRepository


class AIModerationEvidenceRepository(BaseRepository[AIModerationEvidence]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, AIModerationEvidence)

    async def get_by_moderation_id(
        self,
        ai_moderation_id: UUID,
    ) -> list[AIModerationEvidence]:
        stmt = (
            select(AIModerationEvidence)
            .where(AIModerationEvidence.ai_moderation_id == ai_moderation_id)
            .order_by(
                AIModerationEvidence.start_time_ms,
                AIModerationEvidence.id,
            )
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
