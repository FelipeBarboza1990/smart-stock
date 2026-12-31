"""Pedidos de compra: criação, edição do rascunho, envio, recebimento (parcial) e cancelamento."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import PurchaseOrder, PurchaseOrderStatus, User
from app.routers import PageParam, PageSizeParam, paginate
from app.schemas import Page, PurchaseOrderCreate, PurchaseOrderOut, PurchaseOrderUpdate, ReceiveIn
from app.security import current_user
from app.services import purchasing
from app.services.forecasting import as_utc
from app.services.stock import money

router = APIRouter(prefix="/api/purchase-orders", tags=["pedidos de compra"])


def order_out(order: PurchaseOrder) -> dict:
    return {
        "id": order.id,
        "number": purchasing.order_number(order.id),
        "supplier_id": order.supplier_id,
        "supplier_name": order.supplier.name,
        "location_id": order.location_id,
        "location_code": order.location.code,
        "status": order.status,
        "notes": order.notes,
        "created_by": order.created_by.full_name if order.created_by else None,
        "created_at": as_utc(order.created_at),
        "sent_at": order.sent_at,
        "received_at": order.received_at,
        "cancelled_at": order.cancelled_at,
        "total": purchasing.order_total(order),
        "items": [
            {
                "id": i.id,
                "product_id": i.product_id,
                "product_sku": i.product.sku,
                "product_name": i.product.name,
                "unit": i.product.unit,
                "quantity": i.quantity,
                "quantity_received": i.quantity_received,
                "unit_cost": i.unit_cost,
                "total": money(i.quantity * i.unit_cost),
            }
            for i in order.items
        ],
    }


def _fresh(db: Session, order_id: int) -> dict:
    db.expire_all()
    return order_out(purchasing.get_order(db, order_id))


@router.get("", response_model=Page[PurchaseOrderOut], summary="Lista pedidos")
def list_orders(
    status: Annotated[list[PurchaseOrderStatus] | None, Query(description="Um ou mais status")] = None,
    supplier_id: int | None = None,
    page: PageParam = 1,
    page_size: PageSizeParam = 20,
    db: Session = Depends(get_db),
    _: User = Depends(current_user),
):
    stmt = select(PurchaseOrder).order_by(PurchaseOrder.created_at.desc(), PurchaseOrder.id.desc())
    if status:
        stmt = stmt.where(PurchaseOrder.status.in_([s.value for s in status]))
    if supplier_id is not None:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
    items, total = paginate(db, stmt, page, page_size)
    return {"items": [order_out(o) for o in items], "total": total, "page": page, "page_size": page_size}


@router.get("/{order_id}", response_model=PurchaseOrderOut, summary="Detalhe do pedido")
def get_order(order_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    return order_out(purchasing.get_order(db, order_id))


@router.post("", response_model=PurchaseOrderOut, status_code=201, summary="Cria pedido em rascunho")
def create_order(body: PurchaseOrderCreate, db: Session = Depends(get_db), user: User = Depends(current_user)):
    order = purchasing.create_order(db, user, body.supplier_id, body.location_id, body.items, body.notes)
    return _fresh(db, order.id)


@router.put("/{order_id}", response_model=PurchaseOrderOut, summary="Edita pedido em rascunho")
def update_order(
    order_id: int, body: PurchaseOrderUpdate, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    order = purchasing.get_order(db, order_id)
    changes = body.model_dump(exclude_unset=True, exclude={"items"})
    purchasing.update_order(db, user, order, changes, body.items)
    return _fresh(db, order_id)


@router.post("/{order_id}/send", response_model=PurchaseOrderOut, summary="Envia o pedido ao fornecedor")
def send_order(order_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    purchasing.send_order(db, user, purchasing.get_order(db, order_id))
    return _fresh(db, order_id)


@router.post("/{order_id}/cancel", response_model=PurchaseOrderOut, summary="Cancela pedido em rascunho ou enviado")
def cancel_order(
    order_id: int,
    reason: Annotated[str | None, Body(embed=True, max_length=200)] = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    purchasing.cancel_order(db, user, purchasing.get_order(db, order_id), reason)
    return _fresh(db, order_id)


@router.post(
    "/{order_id}/receive",
    response_model=PurchaseOrderOut,
    summary="Recebe itens (total ou parcial): gera entradas e atualiza o custo médio",
)
def receive_order(order_id: int, body: ReceiveIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    purchasing.receive_order(db, user, order_id, body.items, body.note)
    return _fresh(db, order_id)
