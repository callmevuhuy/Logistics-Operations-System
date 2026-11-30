"""Pagination primitives for list endpoints (NFR-06)."""

from pydantic import BaseModel, ConfigDict, Field


class PageParams(BaseModel):
    """Validated pagination query parameters."""

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)

    @property
    def offset(self) -> int:
        """Return SQL OFFSET."""
        return (self.page - 1) * self.page_size


class PageResult[T](BaseModel):
    """Paginated response envelope."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int

    @classmethod
    def build(cls, items: list[T], total: int, params: PageParams) -> "PageResult[T]":
        """Construct a PageResult from items, total count, and PageParams."""
        total_pages = max(1, (total + params.page_size - 1) // params.page_size)
        return cls(
            items=items,
            total=total,
            page=params.page,
            page_size=params.page_size,
            total_pages=total_pages,
        )
