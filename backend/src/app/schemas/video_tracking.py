from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.video import LabelResponse, VideoResponse


class VideoViewCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    watch_time: int = Field(ge=0)
    replay_count: int = Field(default=0, ge=0)


class VideoViewResponse(BaseModel):
    accepted: bool
    qualified_view: bool


class VideoFeedOwnerResponse(BaseModel):
    id: UUID
    username: str
    display_name: str
    avatar_url: str | None


class VideoFeedItemResponse(VideoResponse):
    owner: VideoFeedOwnerResponse
    labels: list[LabelResponse]
    playback_url: str
    playback_expires_in: int


class VideoFeedResponse(BaseModel):
    items: list[VideoFeedItemResponse]
