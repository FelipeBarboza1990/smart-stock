"""Reposição inteligente: previsão -> estoque de segurança -> ponto de pedido -> quantidade sugerida.

Política de revisão periódica semanal com ponto de pedido (s, S):
- L  = prazo de entrega em semanas (lead time do produto / 7); R = 1 semana (revisão semanal das compras).
- Estoque de segurança  SS = z * sigma * sqrt(L), z = 1,65 (nível de serviço de ~95% por ciclo).
- Ponto de pedido       s  = previsão semanal * L + SS.
- Nível máximo          S  = previsão semanal * (L + R) + z * sigma * sqrt(L + R), nunca abaixo do mínimo.
- Posição de estoque    = saldo + pendente de pedidos enviados.
- Se posição <= max(s, mínimo): sugere S - posição, arredondado para cima.
"""

import math
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Location, Product, PurchaseOrder, User
from app.schemas import PurchaseOrderItemIn
from app.services import BusinessRuleError, NotFoundError
from app.services import forecasting as fc
from app.services.purchasing import create_order
from app.services.stock import ZERO, on_hand_by_product, on_order_by_product

Z_SERVICE_LEVEL = 1.65
REVIEW_PERIOD_WEEKS = 1.0
FORECAST_WEEKS_AHEAD = 8
# Previsão acima de 2x a média anual: provável pico de estação. Sinaliza para o comprador revisar.
PEAK_RATIO = 2.0


def _q(value: float, places: str = "0.01") -> Decimal:
    return Decimal(str(value)).quantize(Decimal(places))


def _br(value: float) -> str:
    """Número com 1 casa e vírgula decimal, para as mensagens exibidas ao usuário."""
    return f"{value:.1f}".replace(".", ",").removesuffix(",0")


def compute(product: Product, history: list[float], on_hand: Decimal, on_order: Decimal) -> tuple[dict, fc.Fit]:
    y = fc.trim_leading_zeros(history)
    model = fc.fit(y)
    weekly = model.forecast(1) if y else 0.0
    sigma = fc.residual_sigma(y, model.fitted) if y else 0.0
    lead_weeks = product.lead_time_days / 7
    safety = Z_SERVICE_LEVEL * sigma * math.sqrt(lead_weeks)
    reorder_point = weekly * lead_weeks + safety
    cover = lead_weeks + REVIEW_PERIOD_WEEKS
    order_up_to = max(weekly * cover + Z_SERVICE_LEVEL * sigma * math.sqrt(cover), float(product.min_stock))
    position = on_hand + on_order
    trigger = max(reorder_point, float(product.min_stock))
    needs = bool(product.is_active) and (float(position) <= trigger) and (order_up_to > 0)
    quantity = (Decimal(str(order_up_to)) - position).quantize(Decimal("1"), rounding=ROUND_CEILING) if needs else ZERO
    if needs and quantity <= 0:
        needs, quantity = False, ZERO
    annual_mean = sum(y) / len(y) if y else 0.0
    attention = None
    if y and len(y) < fc.MIN_TRAIN_WEEKS:
        attention = f"Histórico curto ({len(y)} semanas): previsão pela média simples."
    elif len(y) >= 26 and weekly > PEAK_RATIO * annual_mean:
        attention = (
            f"Demanda recente {_br(weekly / annual_mean)}x a média do ano: pode ser pico sazonal, "
            "que o modelo não antecipa. Revise a quantidade antes de comprar."
        )
    if needs:
        reason = (
            f"Posição {_br(float(position))} (saldo + pedidos) ≤ gatilho {_br(trigger)} "
            f"(ponto de pedido {_br(reorder_point)}, mínimo {_br(float(product.min_stock))})"
        )
    elif not y:
        reason = "Sem vendas nas últimas 52 semanas"
    else:
        reason = f"Posição {_br(float(position))} acima do gatilho {_br(trigger)}"
    suggestion = {
        "product_id": product.id,
        "sku": product.sku,
        "name": product.name,
        "unit": product.unit,
        "supplier_id": product.supplier_id,
        "supplier_name": product.supplier.name if product.supplier else None,
        "lead_time_days": product.lead_time_days,
        "weekly_forecast": _q(weekly),
        "forecast_sigma": _q(sigma),
        "safety_stock": _q(safety),
        "reorder_point": _q(reorder_point),
        "order_up_to": _q(order_up_to),
        "on_hand": on_hand,
        "on_order": on_order,
        "min_stock": product.min_stock,
        "suggested_quantity": quantity,
        "unit_cost": product.cost,
        "needs_order": needs,
        "reason": reason,
        "attention": attention,
    }
    return suggestion, model


def suggestions(db: Session, now: datetime | None = None, only_needed: bool = False) -> list[dict]:
    now = now or datetime.now(UTC)
    products = db.scalars(select(Product).where(Product.is_active.is_(True)).order_by(Product.name)).all()
    _, series = fc.weekly_demand(db, now)
    on_hand = on_hand_by_product(db)
    on_order = on_order_by_product(db)
    result = []
    for product in products:
        item, _ = compute(
            product,
            series.get(product.id, []),
            on_hand.get(product.id, ZERO),
            on_order.get(product.id, ZERO),
        )
        if item["needs_order"] or not only_needed:
            result.append(item)
    result.sort(key=lambda s: (not s["needs_order"], s["supplier_name"] or "", s["name"]))
    return result


def product_forecast(db: Session, product_id: int, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    product = db.get(Product, product_id)
    if product is None:
        raise NotFoundError("Produto não encontrado.")
    week_starts, series = fc.weekly_demand(db, now, product_ids=[product_id])
    history = series.get(product_id, [0.0] * len(week_starts))
    suggestion, model = compute(
        product,
        history,
        on_hand_by_product(db, [product_id]).get(product_id, ZERO),
        on_order_by_product(db).get(product_id, ZERO),
    )
    offset = len(history) - len(model.fitted)  # semanas antes da primeira venda
    points = [
        {
            "week_start": week,
            "actual": _q(value),
            "fitted": _q(model.fitted[i - offset]) if i >= offset and model.fitted[i - offset] is not None else None,
            "forecast": None,
        }
        for i, (week, value) in enumerate(zip(week_starts, history, strict=True))
    ]
    last = week_starts[-1] if week_starts else now.date()
    for h in range(1, FORECAST_WEEKS_AHEAD + 1):
        points.append(
            {
                "week_start": last + timedelta(weeks=h),
                "actual": None,
                "fitted": None,
                "forecast": _q(model.forecast(h)),
            }
        )
    return {
        "product_id": product.id,
        "model": model.model,
        "alpha": model.alpha,
        "series": points,
        "suggestion": suggestion,
    }


def run_backtest(db: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    _, series = fc.weekly_demand(db, now)
    lead = {p.id: fc.lead_time_weeks(p.lead_time_days) for p in db.scalars(select(Product))}
    scores = fc.backtest(series, lead)
    evaluated = sum(1 for y in series.values() if len(fc.trim_leading_zeros(y)) >= fc.MIN_TRAIN_WEEKS + fc.TEST_WEEKS)
    return {
        "weeks_history": fc.WEEKS_HISTORY,
        "test_weeks": fc.TEST_WEEKS,
        "products": evaluated,
        "selected_model": fc.SELECTED_MODEL,
        "models": [s.__dict__ for s in scores],
    }


def generate_orders(
    db: Session, user: User, items: list[tuple[int, Decimal]], location_id: int | None = None
) -> list[PurchaseOrder]:
    """Cria um pedido em rascunho por fornecedor com os itens escolhidos (custo de referência do produto)."""
    ids = [pid for pid, _ in items]
    if len(ids) != len(set(ids)):
        raise BusinessRuleError("Cada produto pode aparecer só uma vez.", 422)
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(ids)))}
    missing = [str(pid) for pid in ids if pid not in products]
    if missing:
        raise NotFoundError(f"Produto não encontrado: {', '.join(missing)}.")
    no_supplier = [products[pid].sku for pid in ids if products[pid].supplier_id is None]
    if no_supplier:
        raise BusinessRuleError(f"Produtos sem fornecedor cadastrado: {', '.join(no_supplier)}.", 422)
    if location_id is None:
        location_id = db.scalar(select(Location.id).where(Location.is_active.is_(True)).order_by(Location.id))
        if location_id is None:
            raise BusinessRuleError("Cadastre um local ativo para receber as compras.", 422)

    by_supplier: dict[int, list[PurchaseOrderItemIn]] = defaultdict(list)
    for pid, qty in items:
        product = products[pid]
        by_supplier[product.supplier_id].append(
            PurchaseOrderItemIn(product_id=pid, quantity=qty, unit_cost=product.cost)
        )
    orders = [
        create_order(
            db, user, supplier_id, location_id, order_items, notes="Gerado pela reposição inteligente", commit=False
        )
        for supplier_id, order_items in sorted(by_supplier.items())
    ]
    db.commit()
    return orders
