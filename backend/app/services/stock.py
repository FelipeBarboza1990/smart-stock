"""Razão de estoque (ledger): toda alteração de saldo é uma linha em `stock_movements`.

Garantias:
- Saldo = soma das quantidades por produto e local. Nada de coluna "saldo" para ficar dessincronizada.
- Saldo nunca negativo: a validação roda dentro da transação, depois de travar os produtos envolvidos.
  No PostgreSQL a trava é `SELECT ... FOR UPDATE` nas linhas de `products` (em ordem de id, sem deadlock):
  dois pedidos simultâneos para o mesmo produto são serializados e o segundo enxerga a saída do primeiro.
  No SQLite (demo/testes) a trava é um lock do processo, já que o SQLite não tem trava de linha.
- Custo médio ponderado móvel atualizado a cada entrada, no mesmo lock.
"""

import threading
import uuid
from collections import defaultdict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, lazyload

from app.models import (
    Location,
    MovementType,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    StockMovement,
    User,
)
from app.services import BusinessRuleError, NotFoundError

ZERO = Decimal("0")
COST_STEP = Decimal("0.0001")
MONEY_STEP = Decimal("0.01")
_sqlite_lock = threading.Lock()


def dec(value) -> Decimal:
    """Normaliza o retorno do banco (Decimal no PostgreSQL, float em agregações do SQLite)."""
    if value is None:
        return ZERO
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value)).quantize(COST_STEP)


def money(value: Decimal) -> Decimal:
    """Valor em reais com 2 casas, arredondamento comercial (meio para cima)."""
    return value.quantize(MONEY_STEP, rounding=ROUND_HALF_UP)


def fmt_qty(value: Decimal) -> str:
    return f"{value.normalize():f}"


def next_average_cost(qty_before: Decimal, avg_before: Decimal, qty_in: Decimal, unit_cost: Decimal) -> Decimal:
    """Custo médio ponderado móvel: (saldo x custo médio + entrada x custo da entrada) / novo saldo."""
    if qty_before <= 0:
        return unit_cost.quantize(COST_STEP)
    total = qty_before + qty_in
    return ((qty_before * avg_before + qty_in * unit_cost) / total).quantize(COST_STEP)


def stock_status(on_hand: Decimal, min_stock: Decimal) -> str:
    if on_hand <= 0:
        return "out_of_stock"
    if on_hand < min_stock:
        return "below_min"
    return "ok"


# --- consultas de saldo -------------------------------------------------------------------------------


def balances(db: Session, product_ids: Iterable[int] | None = None) -> dict[tuple[int, int], Decimal]:
    """Saldo por (produto, local), calculado do razão."""
    stmt = select(StockMovement.product_id, StockMovement.location_id, func.sum(StockMovement.quantity)).group_by(
        StockMovement.product_id, StockMovement.location_id
    )
    if product_ids is not None:
        stmt = stmt.where(StockMovement.product_id.in_(list(product_ids)))
    return {(pid, lid): dec(total) for pid, lid, total in db.execute(stmt)}


def on_hand_by_product(db: Session, product_ids: Iterable[int] | None = None) -> dict[int, Decimal]:
    totals: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for (pid, _lid), qty in balances(db, product_ids).items():
        totals[pid] += qty
    return dict(totals)


def on_order_by_product(db: Session) -> dict[int, Decimal]:
    """Quantidade pendente de recebimento em pedidos enviados ou recebidos parcialmente."""
    stmt = (
        select(PurchaseOrderItem.product_id, func.sum(PurchaseOrderItem.quantity - PurchaseOrderItem.quantity_received))
        .join(PurchaseOrder)
        .where(PurchaseOrder.status.in_([PurchaseOrderStatus.SENT, PurchaseOrderStatus.PARTIALLY_RECEIVED]))
        .group_by(PurchaseOrderItem.product_id)
    )
    return {pid: dec(qty) for pid, qty in db.execute(stmt)}


# --- transação com trava -----------------------------------------------------------------------------


@contextmanager
def locked_products(db: Session, product_ids: Iterable[int]) -> Iterator[dict[int, Product]]:
    """Abre a seção crítica de estoque: trava os produtos, entrega-os e faz commit (ou rollback) no fim."""
    ids = sorted(set(product_ids))
    use_process_lock = db.get_bind().dialect.name == "sqlite"
    if use_process_lock:
        _sqlite_lock.acquire()
    try:
        stmt = (
            select(Product)
            .where(Product.id.in_(ids))
            .order_by(Product.id)
            .options(lazyload("*"))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        products = {p.id: p for p in db.scalars(stmt)}
        missing = set(ids) - products.keys()
        if missing:
            raise NotFoundError(f"Produto não encontrado: {', '.join(map(str, sorted(missing)))}.")
        yield products
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        if use_process_lock:
            _sqlite_lock.release()


@dataclass
class Line:
    product_id: int
    location_id: int
    quantity: Decimal  # com sinal
    type: MovementType
    unit_cost: Decimal | None = None  # obrigatório nas entradas; demais usam o custo médio
    transfer_group: str | None = None


def _active_locations(db: Session, ids: Iterable[int]) -> dict[int, Location]:
    ids = set(ids)
    locations = {loc.id: loc for loc in db.scalars(select(Location).where(Location.id.in_(ids)))}
    for lid in ids:
        if lid not in locations:
            raise NotFoundError(f"Local {lid} não encontrado.")
        if not locations[lid].is_active:
            raise BusinessRuleError(f"O local {locations[lid].code} está inativo.", 422)
    return locations


def apply_lines(
    db: Session,
    user: User | None,
    products: dict[int, Product],
    lines: list[Line],
    reason: str,
    reference: str | None = None,
    purchase_order_id: int | None = None,
) -> list[StockMovement]:
    """Valida e grava as linhas. Precisa rodar dentro de `locked_products` com todos os produtos das linhas."""
    locations = _active_locations(db, {line.location_id for line in lines})
    for line in lines:
        if not products[line.product_id].is_active:
            raise BusinessRuleError(f"O produto {products[line.product_id].sku} está inativo.", 422)

    current = balances(db, products.keys())
    running = defaultdict(lambda: ZERO, current)
    totals: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for (pid, _lid), qty in current.items():
        totals[pid] += qty

    movements = []
    for line in lines:
        product = products[line.product_id]
        key = (line.product_id, line.location_id)
        if line.quantity < 0 and running[key] + line.quantity < 0:
            raise BusinessRuleError(
                f"Saldo insuficiente de {product.sku} em {locations[line.location_id].code}: "
                f"disponível {fmt_qty(running[key])}, solicitado {fmt_qty(-line.quantity)}."
            )
        if line.type == MovementType.IN:
            assert line.unit_cost is not None
            product.avg_cost = next_average_cost(totals[product.id], product.avg_cost, line.quantity, line.unit_cost)
            unit_cost = line.unit_cost
        else:
            unit_cost = product.avg_cost
        running[key] += line.quantity
        totals[product.id] += line.quantity
        movement = StockMovement(
            product_id=line.product_id,
            location_id=line.location_id,
            type=line.type.value,
            quantity=line.quantity,
            unit_cost=unit_cost,
            reason=reason,
            reference=reference,
            purchase_order_id=purchase_order_id,
            transfer_group=line.transfer_group,
            user_id=user.id if user else None,
        )
        db.add(movement)
        movements.append(movement)
    db.flush()
    return movements


# --- operações públicas -----------------------------------------------------------------------------


def register_entry(
    db: Session,
    user: User,
    product_id: int,
    location_id: int,
    quantity: Decimal,
    unit_cost: Decimal,
    reason: str,
    reference: str | None = None,
) -> list[StockMovement]:
    with locked_products(db, [product_id]) as products:
        line = Line(product_id, location_id, quantity, MovementType.IN, unit_cost=unit_cost)
        return apply_lines(db, user, products, [line], reason, reference)


def register_exit(
    db: Session,
    user: User,
    product_id: int,
    location_id: int,
    quantity: Decimal,
    reason: str,
    reference: str | None = None,
) -> list[StockMovement]:
    with locked_products(db, [product_id]) as products:
        line = Line(product_id, location_id, -quantity, MovementType.OUT)
        return apply_lines(db, user, products, [line], reason, reference)


def register_adjustment(
    db: Session, user: User, product_id: int, location_id: int, counted_quantity: Decimal, reason: str
) -> list[StockMovement]:
    with locked_products(db, [product_id]) as products:
        current = balances(db, [product_id]).get((product_id, location_id), ZERO)
        delta = counted_quantity - current
        if delta == 0:
            raise BusinessRuleError("A contagem é igual ao saldo atual: não há o que ajustar.", 422)
        line = Line(product_id, location_id, delta, MovementType.ADJUSTMENT)
        return apply_lines(db, user, products, [line], reason, reference="Inventário")


def register_transfer(
    db: Session,
    user: User,
    product_id: int,
    from_location_id: int,
    to_location_id: int,
    quantity: Decimal,
    reason: str,
) -> list[StockMovement]:
    if from_location_id == to_location_id:
        raise BusinessRuleError("Origem e destino da transferência precisam ser diferentes.", 422)
    group = str(uuid.uuid4())
    with locked_products(db, [product_id]) as products:
        lines = [
            Line(product_id, from_location_id, -quantity, MovementType.TRANSFER, transfer_group=group),
            Line(product_id, to_location_id, quantity, MovementType.TRANSFER, transfer_group=group),
        ]
        return apply_lines(db, user, products, lines, reason)
