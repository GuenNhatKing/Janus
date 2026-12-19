from collections.abc import Sequence
from typing import Any, Generic, TypeVar

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import Base

T = TypeVar("T", bound=Base)


@dataclass(config=ConfigDict(arbitrary_types_allowed=True))
class Page(Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int


class BaseRepository(Generic[T]):
    def __init__(self, db: AsyncSession, model: type[T]):
        self.db = db
        self.model = model

    async def get_by_id(self, id: Any) -> T | None:
        return await self.db.get(self.model, id)

    async def get_by_field(self, field: str, value: Any) -> T | None:
        column = getattr(self.model, field, None)
        if column is None:
            raise ValueError(f"Model {self.model.__name__} không có trường '{field}'")

        stmt = select(self.model).where(column == value)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_all(self) -> list[T]:
        result = await self.db.execute(select(self.model))
        return list(result.scalars().all())

    async def exists(self, conditions: Sequence[ColumnElement[bool]]) -> bool:
        stmt = select(1).select_from(self.model).where(*conditions).limit(1)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def count(
        self,
        conditions: Sequence[ColumnElement[bool]] | None = None,
    ) -> int:
        where_clauses = conditions or ()
        stmt = select(func.count()).select_from(self.model).where(*where_clauses)
        result = await self.db.execute(stmt)
        return result.scalar_one()

    async def create(self, data: dict[str, Any]) -> T:
        instance = self.model(**data)
        self.db.add(instance)
        await self.db.flush()
        return instance

    async def update(self, instance: T, data: dict[str, Any]) -> T:
        for key, value in data.items():
            if hasattr(instance, key):
                setattr(instance, key, value)

        await self.db.flush()
        return instance

    async def delete(self, instance: T) -> None:
        await self.db.delete(instance)
        await self.db.flush()

    async def get_with_pagination(
        self,
        page: int,
        page_size: int,
        order_by: Sequence[ColumnElement[Any]],
        conditions: Sequence[ColumnElement[bool]] | None = None,
    ) -> Page[T]:
        if not order_by:
            raise ValueError("Phải chỉ định ít nhất một điều kiện order_by")
        if page < 1 or page_size < 1:
            raise ValueError("page và page_size phải lớn hơn hoặc bằng 1")

        where_clauses = conditions or ()

        total = await self.count(where_clauses)
        total_pages = (total + page_size - 1) // page_size
        offset = (page - 1) * page_size

        items_stmt = (
            select(self.model)
            .where(*where_clauses)
            .order_by(*order_by)
            .offset(offset)
            .limit(page_size)
        )
        items = list((await self.db.execute(items_stmt)).scalars().all())

        return Page(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )
