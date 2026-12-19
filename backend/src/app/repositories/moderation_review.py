from sqlalchemy.ext.asyncio import AsyncSession

from app.models.moderation_review import ModerationReview
from app.repositories.base import BaseRepository


class ModerationReviewRepository(BaseRepository[ModerationReview]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, ModerationReview)
