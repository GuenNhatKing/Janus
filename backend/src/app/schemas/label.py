from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.constants import LABEL_NAME_MAX_LENGTH, LABEL_SLUG_MAX_LENGTH
from app.schemas.video import LabelResponse


LabelName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=LABEL_NAME_MAX_LENGTH,
    ),
]
LabelSlug = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=LABEL_SLUG_MAX_LENGTH,
    ),
]


class LabelCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: LabelName
    slug: LabelSlug
    description: str | None = None


class LabelUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: LabelName = Field(default=None, validate_default=False)
    slug: LabelSlug = Field(default=None, validate_default=False)
    description: str | None = None


class LabelListResponse(BaseModel):
    items: list[LabelResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
