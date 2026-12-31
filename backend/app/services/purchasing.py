"""Pedidos de compra: rascunho -> enviado -> recebido (parcial ou total), ou cancelado.

O recebimento gera movimentos de entrada no local de destino e atualiza o custo médio, tudo na mesma
transação e com os produtos travados (ver services/stock.py).
"""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, lazyload

from app.audit import record
from app.models import (
    Location,
    MovementType,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    Supplier,
    User,
)
from app.schemas import PurchaseOrderItemIn, ReceiveItemIn
from app.services import BusinessRuleError, NotFoundError
from app.services.stock import Line, apply_lines, fmt_qty, locked_products, money

Status = PurchaseOrderStatus
STATUS_LABELS = {
    Status.DRAFT: "rascunho",
    Status.SENT: "enviado",
    Status.PARTIALLY_RECEIVED: "recebido parcialmente",
    Status.RECEIVED: "recebido",
    Status.CANCELLED: "cancelado",
}


def order_number(order_id: int) -> str:
    return f"PC-{order_id:05d}"


def get_order(db: Session, order_id: int) -> PurchaseOrder:
    order = db.get(PurchaseOrder, order_id)
    if order is None:
        raise NotFoundError("Pedido de compra não encontrado.")
    return order


def _require_status(order: PurchaseOrder, allowed: set[Status], action: str) -> None:
    if order.status not in allowed:
        raise BusinessRuleError(
            f"Não é possível {action} um pedido com status {STATUS_LABELS[Status(order.status)]}.", 409
        )


def _validate_refs(db: Session, supplier_id: int | None, location_id: int | None) -> None:
    if supplier_id is not None:
        supplier = db.get(Supplier, supplier_id)
        if supplier is None:
            raise NotFoundError("Fornecedor não encontrado.")
        if not supplier.is_active:
            raise BusinessRuleError("Fornecedor inativo.", 422)
    if location_id is not None:
        location = db.get(Location, location_id)
        if location is None:
            raise NotFoundError("Local não encontrado.")
        if not location.is_active:
            raise BusinessRuleError("Local de destino inativo.", 422)


def _build_items(db: Session, items: list[PurchaseOrderItemIn]) -> list[PurchaseOrderItem]:
    ids = [i.product_id for i in items]
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(ids)))}
    result = []
    for item in items:
        product = products.get(item.product_id)
        if product is None:
            raise NotFoundError(f"Produto {item.product_id} não encontrado.")
        if not product.is_active:
            raise BusinessRuleError(f"O produto {product.sku} está inativo.", 422)
        result.append(PurchaseOrderItem(product_id=product.id, quantity=item.quantity, unit_cost=item.unit_cost))
    return result


def create_order(
    db: Session,
    user: User,
    supplier_id: int,
    location_id: int,
    items: list[PurchaseOrderItemIn],
    notes: str | None = None,
    commit: bool = True,
) -> PurchaseOrder:
    _validate_refs(db, supplier_id, location_id)
    order = PurchaseOrder(
        supplier_id=supplier_id,
        location_id=location_id,
        notes=notes,
        created_by_id=user.id,
        status=Status.DRAFT.value,
        items=_build_items(db, items),
    )
    db.add(order)
    db.flush()
    record(db, user, "create", "purchase_order", order.id, {"itens": len(items), "fornecedor_id": supplier_id})
    if commit:
        db.commit()
    return order


def update_order(
    db: Session,
    user: User,
    order: PurchaseOrder,
    changes: dict,
    items: list[PurchaseOrderItemIn] | None,
) -> PurchaseOrder:
    _require_status(order, {Status.DRAFT}, "editar")
    if "location_id" in changes and changes["location_id"] is not None:
        _validate_refs(db, None, changes["location_id"])
        order.location_id = changes["location_id"]
    if "notes" in changes:
        order.notes = changes["notes"]
    if items is not None:
        order.items.clear()
        db.flush()  # remove os itens antigos antes de inserir (restrição única por produto)
        order.items.extend(_build_items(db, items))
    record(db, user, "update", "purchase_order", order.id, {"campos": sorted(changes)})
    db.commit()
    db.refresh(order)
    return order


def send_order(db: Session, user: User, order: PurchaseOrder) -> PurchaseOrder:
    _require_status(order, {Status.DRAFT}, "enviar")
    order.status = Status.SENT.value
    order.sent_at = datetime.now(UTC)
    record(db, user, "send", "purchase_order", order.id, None)
    db.commit()
    return order


def cancel_order(db: Session, user: User, order: PurchaseOrder, reason: str | None = None) -> PurchaseOrder:
    # Pedido com recebimento parcial já gerou entradas: não pode ser cancelado (o histórico ficaria incoerente).
    _require_status(order, {Status.DRAFT, Status.SENT}, "cancelar")
    order.status = Status.CANCELLED.value
    order.cancelled_at = datetime.now(UTC)
    record(db, user, "cancel", "purchase_order", order.id, {"motivo": reason} if reason else None)
    db.commit()
    return order


def receive_order(
    db: Session, user: User, order_id: int, items: list[ReceiveItemIn], note: str | None = None
) -> PurchaseOrder:
    order = get_order(db, order_id)
    product_ids = [i.product_id for i in order.items]
    with locked_products(db, product_ids) as products:
        # Trava o pedido também: dois recebimentos simultâneos não podem passar da quantidade pedida.
        order = db.scalars(
            select(PurchaseOrder)
            .where(PurchaseOrder.id == order_id)
            .options(lazyload("*"))
            .with_for_update(of=PurchaseOrder)
            .execution_options(populate_existing=True)
        ).one()
        _require_status(order, {Status.SENT, Status.PARTIALLY_RECEIVED}, "receber")
        by_id = {i.id: i for i in order.items}
        seen: set[int] = set()
        lines = []
        for received in items:
            item = by_id.get(received.item_id)
            if item is None:
                raise BusinessRuleError(f"O item {received.item_id} não pertence a este pedido.", 422)
            if item.id in seen:
                raise BusinessRuleError("Cada item pode aparecer só uma vez no recebimento.", 422)
            seen.add(item.id)
            remaining = item.quantity - item.quantity_received
            if received.quantity > remaining:
                raise BusinessRuleError(
                    f"Recebimento de {products[item.product_id].sku} maior que o pendente ({fmt_qty(remaining)}).",
                    422,
                )
            item.quantity_received += received.quantity
            lines.append(Line(item.product_id, order.location_id, received.quantity, MovementType.IN, item.unit_cost))
        reason = f"Recebimento do pedido {order_number(order.id)}" + (f": {note}" if note else "")
        apply_lines(db, user, products, lines, reason, order_number(order.id), purchase_order_id=order.id)
        complete = all(i.quantity_received >= i.quantity for i in order.items)
        order.status = (Status.RECEIVED if complete else Status.PARTIALLY_RECEIVED).value
        if complete:
            order.received_at = datetime.now(UTC)
        record(
            db,
            user,
            "receive",
            "purchase_order",
            order.id,
            {"itens": len(lines), "status": order.status},
        )
    return order


def order_total(order: PurchaseOrder) -> Decimal:
    return money(sum((i.quantity * i.unit_cost for i in order.items), Decimal("0")))
