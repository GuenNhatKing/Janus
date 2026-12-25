from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.dependencies import (
    get_current_active_user,
    get_notification_service,
)
from app.core.enums import NotificationCategory
from app.core.messages import NotificationMessage
from app.models.user import User
from app.schemas.notification import (
    NotificationActorResponse,
    NotificationListResponse,
    NotificationMessageResponse,
    NotificationResponse,
    NotificationUnreadStatusResponse,
)
from app.services.notification_services import NotificationService

router = APIRouter(
    prefix="/notifications",
    tags=["Notifications"],
)


def _build_notification_response(
    notification: object,
    actor_avatar_urls: dict[UUID, str | None],
) -> NotificationResponse:
    base = NotificationResponse.model_validate(notification)
    actor = getattr(notification, "actor", None)
    if actor is not None:
        base = base.model_copy(
            update={
                "actor": NotificationActorResponse(
                    id=actor.id,
                    username=actor.username,
                    display_name=actor.display_name,
                    avatar_url=actor_avatar_urls.get(actor.id, actor.avatar_url),
                )
            }
        )
    return base


@router.get(
    "/unread-status",
    response_model=NotificationUnreadStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Kiểm tra nhanh số thông báo chưa đọc từ Redis cache",
)
async def get_unread_status(
    current_user: Annotated[User, Depends(get_current_active_user)],
    notification_service: Annotated[
        NotificationService, Depends(get_notification_service)
    ],
    since_version: Annotated[int | None, Query(ge=0)] = None,
) -> NotificationUnreadStatusResponse:
    unread_count, version, has_changes = await notification_service.get_unread_status(
        user_id=current_user.id,
        since_version=since_version,
    )
    return NotificationUnreadStatusResponse(
        unread_count=unread_count,
        version=version,
        has_changes=has_changes,
    )


@router.get(
    "/",
    response_model=NotificationListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách thông báo của tài khoản hiện tại",
)
async def list_notifications(
    current_user: Annotated[User, Depends(get_current_active_user)],
    notification_service: Annotated[
        NotificationService, Depends(get_notification_service)
    ],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    is_read: bool | None = None,
    category: NotificationCategory | None = None,
) -> NotificationListResponse:
    result, unread_count = await notification_service.list_notifications(
        user_id=current_user.id,
        page=page,
        page_size=page_size,
        is_read=is_read,
        category=category,
    )
    avatar_urls = await notification_service.get_actor_avatar_urls(result.items)
    return NotificationListResponse(
        items=[
            _build_notification_response(item, avatar_urls)
            for item in result.items
        ],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
        unread_count=unread_count,
    )


@router.patch(
    "/read-all",
    response_model=NotificationMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Đánh dấu tất cả thông báo là đã đọc",
)
async def mark_all_notifications_read(
    current_user: Annotated[User, Depends(get_current_active_user)],
    notification_service: Annotated[
        NotificationService, Depends(get_notification_service)
    ],
) -> NotificationMessageResponse:
    unread_count = await notification_service.mark_all_read(user_id=current_user.id)
    return NotificationMessageResponse(
        message=NotificationMessage.MARKED_ALL_READ.value,
        unread_count=unread_count,
    )


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Đánh dấu một thông báo là đã đọc",
)
async def mark_notification_read(
    notification_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    notification_service: Annotated[
        NotificationService, Depends(get_notification_service)
    ],
) -> NotificationResponse:
    notification, _ = await notification_service.mark_as_read(
        notification_id=notification_id,
        user_id=current_user.id,
    )
    avatar_urls = await notification_service.get_actor_avatar_urls([notification])
    return _build_notification_response(notification, avatar_urls)


@router.delete(
    "/{notification_id}",
    response_model=NotificationMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Xóa một thông báo",
)
async def delete_notification(
    notification_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    notification_service: Annotated[
        NotificationService, Depends(get_notification_service)
    ],
) -> NotificationMessageResponse:
    unread_count = await notification_service.delete_notification(
        notification_id=notification_id,
        user_id=current_user.id,
    )
    return NotificationMessageResponse(
        message=NotificationMessage.DELETED.value,
        unread_count=unread_count,
    )
