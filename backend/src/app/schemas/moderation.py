from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.core.enums import ModerationStatus
from app.core.validator import NonEmptyStr
from app.schemas.video import VideoResponse


class ModerationReviewCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ModerationStatus
    reject_reason: NonEmptyStr | None = None


class ModerationUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    display_name: str
    avatar_url: str | None


class ModerationVideoResponse(VideoResponse):
    model_config = ConfigDict(from_attributes=True)

    owner: ModerationUserResponse
    claimed_by: ModerationUserResponse | None
    claimed_at: datetime | None


class ModerationVideoListResponse(BaseModel):
    items: list[ModerationVideoResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ModerationReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    moderator_id: UUID | None
    moderator: ModerationUserResponse | None
    status: ModerationStatus
    reject_reason: str | None
    created_at: datetime


class ModerationReviewListResponse(BaseModel):
    items: list[ModerationReviewResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
