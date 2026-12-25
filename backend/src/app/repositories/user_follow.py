from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.user_follow import UserFollow
from app.repositories.base import BaseRepository, Page


class UserFollowRepository(BaseRepository[UserFollow]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, UserFollow)

    async def get_followings(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
        search: str | None = None,
    ) -> Page[User]:
        return await self._get_paginated_users(
            user_filter=UserFollow.follower_id == user_id,
            join_condition=UserFollow.following_id == User.id,
            page=page,
            page_size=page_size,
            search=search,
        )

    async def get_followers(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
        search: str | None = None,
    ) -> Page[User]:
        return await self._get_paginated_users(
            user_filter=UserFollow.following_id == user_id,
            join_condition=UserFollow.follower_id == User.id,
            page=page,
            page_size=page_size,
            search=search,
        )

    async def get_following_user_ids(
        self,
        follower_id: UUID,
        target_user_ids: Sequence[UUID],
    ) -> set[UUID]:
        if not target_user_ids:
            return set()
        stmt = select(UserFollow.following_id).where(
            UserFollow.follower_id == follower_id,
            UserFollow.following_id.in_(target_user_ids),
        )
        result = await self.db.execute(stmt)
        return set(result.scalars().all())

    async def delete_follow(self, follower_id: UUID, following_id: UUID) -> None:
        stmt = delete(UserFollow).where(
            UserFollow.follower_id == follower_id,
            UserFollow.following_id == following_id,
        )
        await self.db.execute(stmt)
        await self.db.flush()

    async def _get_paginated_users(
        self,
        user_filter: ColumnElement[bool],
        join_condition: ColumnElement[bool],
        page: int,
        page_size: int,
        search: str | None = None,
    ) -> Page[User]:
        conditions = [
            user_filter,
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        ]
        if search is not None and search.strip():
            search_pattern = f"%{search.strip()}%"
            conditions.append(
                or_(
                    User.username.ilike(search_pattern),
                    User.display_name.ilike(search_pattern),
                )
            )
        total_stmt = (
            select(func.count(User.id))
            .select_from(User)
            .join(UserFollow, join_condition)
            .where(*conditions)
        )
        total = (await self.db.execute(total_stmt)).scalar_one()

        items_stmt = (
            select(User)
            .join(UserFollow, join_condition)
            .where(*conditions)
            .order_by(UserFollow.created_at.desc(), User.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self.db.execute(items_stmt)).scalars().all())

        return Page(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=(total + page_size - 1) // page_size,
        )
