from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.constants import URL_MAX_LENGTH
from app.core.validator import ValidDisplayName, ValidUsername


class UserUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: ValidUsername | None = None
    display_name: ValidDisplayName | None = None
    bio: str | None = None
    avatar_url: str | None = Field(default=None, max_length=URL_MAX_LENGTH)

    @model_validator(mode="after")
    def validate_non_nullable_fields(self) -> "UserUpdateRequest":
        for field in ("username", "display_name"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} không được để trống")

        return self


class UserPublicResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    display_name: str
    bio: str | None
    avatar_url: str | None
    created_at: datetime
    updated_at: datetime


class UserListResponse(BaseModel):
    items: list[UserPublicResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
