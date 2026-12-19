from sqlalchemy.ext.asyncio import AsyncSession

from app.models.access_token_blacklist import AccessTokenBlacklist
from app.repositories.base import BaseRepository


class AccessTokenBlacklistRepository(BaseRepository[AccessTokenBlacklist]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, AccessTokenBlacklist)
