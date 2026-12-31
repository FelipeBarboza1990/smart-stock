"""Rotas HTTP. Validam entrada, checam permissão e chamam os serviços."""

from typing import Annotated

from fastapi import Query
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

PageParam = Annotated[int, Query(ge=1, le=10_000, description="Página (começa em 1)")]
PageSizeParam = Annotated[int, Query(ge=1, le=200, description="Itens por página")]


def paginate(db: Session, stmt: Select, page: int, page_size: int) -> tuple[list, int]:
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    items = db.scalars(stmt.limit(page_size).offset((page - 1) * page_size)).unique().all()
    return list(items), total


def slice_page(rows: list, page: int, page_size: int) -> dict:
    start = (page - 1) * page_size
    return {"items": rows[start : start + page_size], "total": len(rows), "page": page, "page_size": page_size}
