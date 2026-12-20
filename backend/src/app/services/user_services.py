from uuid import UUID

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import VideoStatus, VideoVisibility
from app.core.exceptions import UserNotFoundException, UsernameAlreadyExistsException
from app.models.user import User
from app.models.video import Video
from app.repositories.base import Page
from app.repositories.user import UserRepository
from app.repositories.video import VideoRepository
from app.schemas.user import UserUpdateRequest


class UserService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.user_repo = UserRepository(db)
        self.video_repo = VideoRepository(db)

    async def list_users(
        self,
        page: int,
        page_size: int,
        search: str | None,
    ) -> Page[User]:
        conditions = [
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

        return await self.user_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[User.created_at.desc(), User.id.desc()],
            conditions=conditions,
        )

    async def get_user(self, user_id: UUID) -> User:
        user = await self.user_repo.get_by_id(user_id)
        if user is None or not user.is_active or user.deleted_at is not None:
            raise UserNotFoundException()

        return user

    async def update_me(
        self,
        user: User,
        payload: UserUpdateRequest,
    ) -> User:
        update_data = payload.model_dump(exclude_unset=True)
        if not update_data:
            return user

        username = update_data.get("username")
        if username is not None and await self.user_repo.exists(
            [
                User.username == username,
                User.id != user.id,
            ]
        ):
            raise UsernameAlreadyExistsException()

        try:
            await self.user_repo.update(user, update_data)
            await self.db.commit()
            await self.db.refresh(user)
        except IntegrityError:
            await self.db.rollback()
            if username is not None and await self.user_repo.exists(
                [User.username == username, User.id != user.id]
            ):
                raise UsernameAlreadyExistsException() from None
            raise
        except Exception:
            await self.db.rollback()
            raise

        return user

    async def get_user_videos(
        self,
        user_id: UUID,
        current_user: User | None,
        page: int,
        page_size: int,
        search: str | None,
        status: VideoStatus | None,
        visibility: VideoVisibility | None,
    ) -> Page[Video]:
        user = await self.get_user(user_id)
        conditions = [
            Video.owner_id == user.id,
            Video.deleted_at.is_(None),
        ]

        is_owner = current_user is not None and current_user.id == user.id
        if not is_owner:
            conditions.extend(
                [
                    Video.visibility == VideoVisibility.PUBLIC,
                    Video.status == VideoStatus.PUBLISHED,
                ]
            )

        if status is not None:
            conditions.append(Video.status == status)

        if visibility is not None:
            conditions.append(Video.visibility == visibility)

        if search is not None and search.strip():
            search_pattern = f"%{search.strip()}%"
            conditions.append(
                or_(
                    Video.caption.ilike(search_pattern),
                    Video.description.ilike(search_pattern),
                )
            )

        return await self.video_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[Video.created_at.desc(), Video.id.desc()],
            conditions=conditions,
        )
