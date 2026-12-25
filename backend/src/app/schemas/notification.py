from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.core.enums import NotificationCategory, NotificationType


class NotificationActorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    display_name: str
    avatar_url: str | None = None


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    category: NotificationCategory
    type: NotificationType
    title: str
    message: str
    actor_count: int
    actor: NotificationActorResponse | None = None
    video_id: UUID | None = None
    comment_id: UUID | None = None
    appeal_id: UUID | None = None
    payload: dict[str, Any] | None = None
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
    unread_count: int


class NotificationUnreadStatusResponse(BaseModel):
    unread_count: int
    version: int
    has_changes: bool


class NotificationMessageResponse(BaseModel):
    message: str
    unread_count: int
