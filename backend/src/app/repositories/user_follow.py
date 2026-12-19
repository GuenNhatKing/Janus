from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user_follow import UserFollow
from app.repositories.base import BaseRepository


class UserFollowRepository(BaseRepository[UserFollow]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, UserFollow)
