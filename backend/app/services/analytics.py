"""Posição de estoque, curva ABC, alertas e indicadores do dashboard.

As agregações por produto rodam em SQL; as séries por mês são montadas em Python, porque truncar datas
é diferente no PostgreSQL e no SQLite e os testes rodam nos dois. O volume é pequeno (um ano de movimentos).
"""

import csv
import io
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Location, MovementType, Product, PurchaseOrder, PurchaseOrderStatus, StockMovement
from app.services.forecasting import as_utc
from app.services.stock import ZERO, balances, dec, money, stock_status

STATUS_LABELS = {"ok": "Normal", "below_min": "Abaixo do mínimo", "out_of_stock": "Sem estoque"}


def brl(value: Decimal) -> str:
    """Formata em reais: R$ 1.234,56."""
    return "R$ " + f"{value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


# --- posição --------------------------------------------------------------------------------------------


def stock_position(
    db: Session,
    q: str | None = None,
    category_id: int | None = None,
    status: str | None = None,
    include_inactive: bool = False,
) -> list[dict]:
    stmt = select(Product).order_by(Product.name)
    if not include_inactive:
        stmt = stmt.where(Product.is_active.is_(True))
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(Product.name).like(like) | func.lower(Product.sku).like(like))
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    products = db.scalars(stmt).all()
    locations = db.scalars(select(Location).order_by(Location.id)).all()
    bal = balances(db, [p.id for p in products])
    rows = []
    for p in products:
        by_location = {loc.code: bal.get((p.id, loc.id), ZERO) for loc in locations}
        on_hand = sum(by_location.values(), ZERO)
        row_status = stock_status(on_hand, p.min_stock)
        if status and row_status != status:
            continue
        rows.append(
            {
                "product_id": p.id,
                "sku": p.sku,
                "name": p.name,
                "category_name": p.category.name if p.category else None,
                "unit": p.unit,
                "min_stock": p.min_stock,
                "avg_cost": p.avg_cost,
                "by_location": by_location,
                "on_hand": on_hand,
                "stock_value": money(on_hand * p.avg_cost),
                "status": row_status,
            }
        )
    return rows


def _br_number(value: Decimal) -> str:
    return f"{value.normalize():f}".replace(".", ",")


def stock_csv(rows: list[dict], location_codes: list[str]) -> str:
    """CSV para Excel em português: separador `;`, vírgula decimal e BOM UTF-8."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(
        [
            "SKU",
            "Produto",
            "Categoria",
            "Unidade",
            *[f"Saldo {code}" for code in location_codes],
            "Saldo total",
            "Estoque mínimo",
            "Custo médio",
            "Valor em estoque",
            "Situação",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r["sku"],
                r["name"],
                r["category_name"] or "",
                r["unit"],
                *[_br_number(r["by_location"].get(code, ZERO)) for code in location_codes],
                _br_number(r["on_hand"]),
                _br_number(r["min_stock"]),
                _br_number(r["avg_cost"]),
                _br_number(r["stock_value"]),
                STATUS_LABELS[r["status"]],
            ]
        )
    return "\ufeff" + buffer.getvalue()


# --- ABC e alertas ---------------------------------------------------------------------------------------


def consumption_by_product(db: Session, since: datetime) -> dict[int, tuple[Decimal, Decimal]]:
    """Valor (a custo) e quantidade das saídas por produto desde `since`."""
    stmt = (
        select(
            StockMovement.product_id,
            func.sum(-StockMovement.quantity * StockMovement.unit_cost),
            func.sum(-StockMovement.quantity),
        )
        .where(StockMovement.type == MovementType.OUT.value, StockMovement.created_at >= since)
        .group_by(StockMovement.product_id)
    )
    return {pid: (dec(value), dec(qty)) for pid, value, qty in db.execute(stmt)}


def abc_classification(db: Session, days: int = 365, now: datetime | None = None) -> dict:
    """Curva ABC por valor de consumo: A até 80% do valor acumulado, B até 95%, C o restante."""
    now = now or datetime.now(UTC)
    consumption = consumption_by_product(db, now - timedelta(days=days))
    products = db.scalars(select(Product).where(Product.is_active.is_(True))).all()
    values = sorted(((p, consumption.get(p.id, (ZERO, ZERO))[0]) for p in products), key=lambda pv: (-pv[1], pv[0].sku))
    total = sum((v for _, v in values), ZERO)
    items, cumulative = [], ZERO
    for product, value in values:
        before = cumulative / total if total else Decimal("1")
        cls = "C" if value <= 0 else "A" if before < Decimal("0.80") else "B" if before < Decimal("0.95") else "C"
        cumulative += value
        items.append(
            {
                "product_id": product.id,
                "sku": product.sku,
                "name": product.name,
                "consumption_value": money(value),
                "share": float(value / total) if total else 0.0,
                "cumulative_share": float(cumulative / total) if total else 0.0,
                "abc_class": cls,
            }
        )
    summary = []
    for cls in ("A", "B", "C"):
        group = [i for i in items if i["abc_class"] == cls]
        value = sum((i["consumption_value"] for i in group), ZERO)
        summary.append(
            {
                "abc_class": cls,
                "products": len(group),
                "consumption_value": value,
                "share": float(value / total) if total else 0.0,
            }
        )
    return {"days": days, "total_value": money(total), "summary": summary, "items": items}


def alerts(db: Session, inactive_days: int = 60, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(UTC)
    products = db.scalars(select(Product).where(Product.is_active.is_(True)).order_by(Product.name)).all()
    bal = balances(db)
    on_hand: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for (pid, _), qty in bal.items():
        on_hand[pid] += qty
    last = dict(
        db.execute(
            select(StockMovement.product_id, func.max(StockMovement.created_at)).group_by(StockMovement.product_id)
        ).all()
    )
    limit = now - timedelta(days=inactive_days)
    result = []
    for p in products:
        qty = on_hand[p.id]
        last_at = as_utc(last[p.id]) if last.get(p.id) else None
        base = {
            "product_id": p.id,
            "sku": p.sku,
            "name": p.name,
            "on_hand": qty,
            "min_stock": p.min_stock,
            "last_movement_at": last_at,
        }
        if qty <= 0:
            result.append({**base, "type": "out_of_stock", "message": "Sem estoque"})
        elif qty < p.min_stock:
            result.append(
                {
                    **base,
                    "type": "below_min",
                    "message": f"Saldo {qty.normalize():f} abaixo do mínimo {p.min_stock.normalize():f}",
                }
            )
        reference = last_at or as_utc(p.created_at)
        if qty > 0 and reference < limit:
            days = (now - reference).days
            value = money(qty * p.avg_cost)
            result.append(
                {**base, "type": "no_movement", "message": f"Sem movimentação há {days} dias ({brl(value)} parados)"}
            )
    order = {"out_of_stock": 0, "below_min": 1, "no_movement": 2}
    result.sort(key=lambda a: (order[a["type"]], a["name"]))
    return result


# --- dashboard ------------------------------------------------------------------------------------------


def _month_key(value: datetime) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def _months_back(now: datetime, count: int) -> list[str]:
    year, month = now.year, now.month
    keys = []
    for _ in range(count):
        keys.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(keys))


def dashboard(db: Session, now: datetime | None = None, inactive_days: int = 60) -> dict:
    now = now or datetime.now(UTC)
    year_ago = now - timedelta(days=365)
    position = stock_position(db)
    stock_value = sum((r["stock_value"] for r in position), ZERO)

    months = _months_back(now, 12)
    flows = {m: {"entries_value": ZERO, "exits_value": ZERO} for m in months}
    ledger_value_now = dec(db.scalar(select(func.sum(StockMovement.quantity * StockMovement.unit_cost))))
    rows = db.execute(
        select(StockMovement.type, StockMovement.created_at, StockMovement.quantity * StockMovement.unit_cost).where(
            StockMovement.created_at >= datetime(int(months[0][:4]), int(months[0][5:]), 1, tzinfo=UTC)
        )
    ).all()
    # Valor do estoque no fim de cada mês: parte do valor atual e desfaz os movimentos posteriores.
    after_month: dict[str, Decimal] = defaultdict(lambda: ZERO)
    cogs_year = cogs_90 = ZERO
    for mtype, created_at, value in rows:
        created_at, value = as_utc(created_at), dec(value)
        key = _month_key(created_at)
        after_month[key] += value
        if mtype == MovementType.IN.value and key in flows:
            flows[key]["entries_value"] += value
        elif mtype == MovementType.OUT.value:
            if key in flows:
                flows[key]["exits_value"] -= value
            if created_at >= year_ago:
                cogs_year -= value
            if created_at >= now - timedelta(days=90):
                cogs_90 -= value
    month_end_values = []
    running = ledger_value_now
    for key in reversed(months):
        month_end_values.append(running)
        running -= after_month[key]
    avg_inventory = sum(month_end_values, ZERO) / len(month_end_values)
    turnover = float(cogs_year / avg_inventory) if avg_inventory > 0 else None
    coverage = float(stock_value / (cogs_90 / 90)) if cogs_90 > 0 else None

    consumption = consumption_by_product(db, year_ago)
    names = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(list(consumption))))}
    top = sorted(consumption.items(), key=lambda kv: -kv[1][0])[:10]
    open_orders = db.scalar(
        select(func.count(PurchaseOrder.id)).where(
            PurchaseOrder.status.in_(
                [PurchaseOrderStatus.DRAFT, PurchaseOrderStatus.SENT, PurchaseOrderStatus.PARTIALLY_RECEIVED]
            )
        )
    )
    alert_list = alerts(db, inactive_days, now)
    return {
        "stock_value": money(stock_value),
        "active_products": len(position),
        "below_min": sum(1 for r in position if r["status"] == "below_min"),
        "out_of_stock": sum(1 for r in position if r["status"] == "out_of_stock"),
        "no_movement": sum(1 for a in alert_list if a["type"] == "no_movement"),
        "turnover": round(turnover, 2) if turnover is not None else None,
        "coverage_days": round(coverage, 1) if coverage is not None else None,
        "open_purchase_orders": open_orders or 0,
        "monthly_flow": [
            {"month": m, "entries_value": money(f["entries_value"]), "exits_value": money(f["exits_value"])}
            for m, f in flows.items()
        ],
        "top_products": [
            {
                "product_id": pid,
                "sku": names[pid].sku,
                "name": names[pid].name,
                "consumption_value": money(value),
                "quantity": qty,
            }
            for pid, (value, qty) in top
        ],
        "abc": abc_classification(db, 365, now)["summary"],
    }
