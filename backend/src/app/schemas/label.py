from pydantic import BaseModel

from app.schemas.video import LabelResponse


class LabelListResponse(BaseModel):
    items: list[LabelResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
