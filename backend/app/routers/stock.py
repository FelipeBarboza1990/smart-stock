"""Movimentos de estoque (razão), posição atual e exportação CSV."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Location, MovementType, StockMovement, User
from app.routers import PageParam, PageSizeParam, paginate, slice_page
from app.schemas import AdjustmentIn, EntryIn, ExitIn, MovementIn, MovementOut, Page, StockRow, StockStatus, TransferIn
from app.security import current_user
from app.services import analytics
from app.services import stock as stock_service
from app.services.forecasting import as_utc

router = APIRouter(prefix="/api", tags=["estoque"])


def movement_out(m: StockMovement) -> dict:
    return {
        "id": m.id,
        "type": m.type,
        "product_id": m.product_id,
        "product_sku": m.product.sku,
        "product_name": m.product.name,
        "location_id": m.location_id,
        "location_code": m.location.code,
        "quantity": m.quantity,
        "unit_cost": m.unit_cost,
        "reason": m.reason,
        "reference": m.reference,
        "purchase_order_id": m.purchase_order_id,
        "transfer_group": m.transfer_group,
        "user_id": m.user_id,
        "user_name": m.user.full_name if m.user else None,
        "created_at": as_utc(m.created_at),
    }


@router.get("/movements", response_model=Page[MovementOut], summary="Histórico de movimentos (auditoria)")
def list_movements(
    product_id: int | None = None,
    location_id: int | None = None,
    type: Annotated[MovementType | None, Query(description="entrada, saida, ajuste ou transferencia")] = None,
    user_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: PageParam = 1,
    page_size: PageSizeParam = 50,
    db: Session = Depends(get_db),
    _: User = Depends(current_user),
):
    stmt = select(StockMovement).order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
    if product_id is not None:
        stmt = stmt.where(StockMovement.product_id == product_id)
    if location_id is not None:
        stmt = stmt.where(StockMovement.location_id == location_id)
    if type is not None:
        stmt = stmt.where(StockMovement.type == type.value)
    if user_id is not None:
        stmt = stmt.where(StockMovement.user_id == user_id)
    if date_from is not None:
        stmt = stmt.where(StockMovement.created_at >= datetime.combine(date_from, time.min, tzinfo=UTC))
    if date_to is not None:
        stmt = stmt.where(
            StockMovement.created_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=UTC)
        )
    items, total = paginate(db, stmt, page, page_size)
    return {"items": [movement_out(m) for m in items], "total": total, "page": page, "page_size": page_size}


@router.post(
    "/movements",
    response_model=list[MovementOut],
    status_code=201,
    summary="Registra entrada, saída, ajuste por contagem ou transferência",
)
def create_movement(
    body: Annotated[MovementIn, Body()], db: Session = Depends(get_db), user: User = Depends(current_user)
):
    match body:
        case EntryIn():
            movements = stock_service.register_entry(
                db, user, body.product_id, body.location_id, body.quantity, body.unit_cost, body.reason, body.reference
            )
        case ExitIn():
            movements = stock_service.register_exit(
                db, user, body.product_id, body.location_id, body.quantity, body.reason, body.reference
            )
        case AdjustmentIn():
            movements = stock_service.register_adjustment(
                db, user, body.product_id, body.location_id, body.counted_quantity, body.reason
            )
        case TransferIn():
            movements = stock_service.register_transfer(
                db, user, body.product_id, body.from_location_id, body.to_location_id, body.quantity, body.reason
            )
    for m in movements:
        db.refresh(m)
    return [movement_out(m) for m in movements]


@router.get("/stock", response_model=Page[StockRow], summary="Posição de estoque por produto e local")
def stock_position(
    q: Annotated[str | None, Query(max_length=100)] = None,
    category_id: int | None = None,
    status: StockStatus | None = None,
    page: PageParam = 1,
    page_size: PageSizeParam = 50,
    db: Session = Depends(get_db),
    _: User = Depends(current_user),
):
    return slice_page(analytics.stock_position(db, q, category_id, status), page, page_size)


@router.get(
    "/stock/export.csv",
    summary="Exporta a posição de estoque em CSV (Excel pt-BR)",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
def export_stock(
    q: Annotated[str | None, Query(max_length=100)] = None,
    category_id: int | None = None,
    status: StockStatus | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(current_user),
):
    rows = analytics.stock_position(db, q, category_id, status)
    codes = list(db.scalars(select(Location.code).order_by(Location.id)))
    return Response(
        content=analytics.stock_csv(rows, codes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="posicao-estoque.csv"'},
    )
