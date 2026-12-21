from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.dependencies import (
    get_current_moderator,
    get_current_moderator_or_admin,
    get_moderation_service,
)
from app.core.enums import VideoVisibility
from app.models.user import User
from app.schemas.moderation import (
    ModerationReviewCreateRequest,
    ModerationReviewListResponse,
    ModerationReviewResponse,
    ModerationVideoListResponse,
    ModerationVideoResponse,
)
from app.services.moderation_services import ModerationService

router = APIRouter(
    prefix="/mod/videos",
    tags=["Moderation"],
)


@router.get(
    "",
    response_model=ModerationVideoListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy hàng đợi kiểm duyệt video",
)
async def get_moderation_videos(
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=300)] = None,
    is_claimed: bool | None = None,
    owner_id: UUID | None = None,
    visibility: VideoVisibility | None = None,
) -> ModerationVideoListResponse:
    result = await moderation_service.list_videos(
        page=page,
        page_size=page_size,
        search=search,
        is_claimed=is_claimed,
        owner_id=owner_id,
        visibility=visibility,
    )
    return ModerationVideoListResponse(
        items=[
            ModerationVideoResponse.model_validate(video)
            for video in result.items
        ],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get(
    "/{video_id}",
    response_model=ModerationVideoResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thông tin video dành cho kiểm duyệt",
)
async def get_moderation_video(
    video_id: UUID,
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
) -> ModerationVideoResponse:
    video = await moderation_service.get_video(video_id)
    return ModerationVideoResponse.model_validate(video)


@router.post(
    "/{video_id}/claim",
    response_model=ModerationVideoResponse,
    status_code=status.HTTP_200_OK,
    summary="Nhận kiểm duyệt video",
)
async def claim_moderation_video(
    video_id: UUID,
    current_moderator: Annotated[User, Depends(get_current_moderator)],
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
) -> ModerationVideoResponse:
    video = await moderation_service.claim_video(
        video_id=video_id,
        moderator=current_moderator,
    )
    return ModerationVideoResponse.model_validate(video)


@router.post(
    "/{video_id}/release",
    response_model=ModerationVideoResponse,
    status_code=status.HTTP_200_OK,
    summary="Nhả video khỏi hàng đợi kiểm duyệt",
)
async def release_moderation_video(
    video_id: UUID,
    current_moderator: Annotated[User, Depends(get_current_moderator)],
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
) -> ModerationVideoResponse:
    video = await moderation_service.release_video(
        video_id=video_id,
        moderator=current_moderator,
    )
    return ModerationVideoResponse.model_validate(video)


@router.get(
    "/{video_id}/moderation-reviews",
    response_model=ModerationReviewListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy lịch sử kiểm duyệt video",
)
async def get_moderation_reviews(
    video_id: UUID,
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ModerationReviewListResponse:
    result = await moderation_service.get_review_history(
        video_id=video_id,
        page=page,
        page_size=page_size,
    )
    return ModerationReviewListResponse(
        items=[
            ModerationReviewResponse.model_validate(review)
            for review in result.items
        ],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.post(
    "/{video_id}/moderation-reviews",
    response_model=ModerationReviewResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Duyệt hoặc từ chối video",
)
async def create_moderation_review(
    video_id: UUID,
    payload: ModerationReviewCreateRequest,
    current_moderator: Annotated[User, Depends(get_current_moderator)],
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
) -> ModerationReviewResponse:
    review = await moderation_service.create_review(
        video_id=video_id,
        moderator=current_moderator,
        payload=payload,
    )
    return ModerationReviewResponse.model_validate(review)
