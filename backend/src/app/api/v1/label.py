from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.dependencies import (
    get_label_service,
    get_optional_current_active_user,
    get_storage_service,
)
from app.models.user import User
from app.schemas.label import LabelListResponse
from app.schemas.video import LabelResponse, VideoListResponse, VideoResponse
from app.api.v1.video_responses import get_video_responses
from app.services.label_services import LabelService
from app.services.storage_services import StorageService

router = APIRouter(
    prefix="/labels",
    tags=["Labels"],
)


@router.get(
    "/",
    response_model=LabelListResponse,
    status_code=status.HTTP_200_OK,
    summary="Tìm kiếm và lấy danh sách nhãn",
)
async def get_labels(
    label_service: Annotated[LabelService, Depends(get_label_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=300)] = None,
) -> LabelListResponse:
    result = await label_service.list_labels(
        page=page,
        page_size=page_size,
        search=search,
    )
    return LabelListResponse(
        items=[LabelResponse.model_validate(label) for label in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get(
    "/{slug}/videos",
    response_model=VideoListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách video theo nhãn",
)
async def get_label_videos(
    slug: str,
    label_service: Annotated[LabelService, Depends(get_label_service)],
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> VideoListResponse:
    result = await label_service.get_label_videos(
        slug=slug,
        current_user=current_user,
        page=page,
        page_size=page_size,
    )
    return VideoListResponse(
        items=await get_video_responses(result.items, VideoResponse, storage_service),
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get(
    "/{slug}",
    response_model=LabelResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thông tin nhãn theo slug",
)
async def get_label(
    slug: str,
    label_service: Annotated[LabelService, Depends(get_label_service)],
) -> LabelResponse:
    label = await label_service.get_label_by_slug(slug)
    return LabelResponse.model_validate(label)
