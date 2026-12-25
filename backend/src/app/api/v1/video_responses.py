from typing import TypeVar

from app.models.video import Video
from app.schemas.video import VideoResponse
from app.services.storage_services import StorageService
from app.services.thumbnail_services import get_thumbnail_download_urls

VideoResponseT = TypeVar("VideoResponseT", bound=VideoResponse)


async def get_video_response(
    video: Video,
    response_model: type[VideoResponseT],
    storage_service: StorageService,
) -> VideoResponseT:
    responses = await get_video_responses(
        [video],
        response_model,
        storage_service,
    )
    return responses[0]


async def get_video_responses(
    videos: list[Video],
    response_model: type[VideoResponseT],
    storage_service: StorageService,
) -> list[VideoResponseT]:
    thumbnail_urls = await get_thumbnail_download_urls(
        storage_service=storage_service,
        thumbnail_paths=[video.thumbnail_path for video in videos],
    )
    return [
        response_model.model_validate(video).model_copy(
            update={"thumbnail_url": thumbnail_url}
        )
        for video, thumbnail_url in zip(videos, thumbnail_urls, strict=True)
    ]
