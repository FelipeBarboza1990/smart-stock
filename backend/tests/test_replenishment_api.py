from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.models import MovementType, StockMovement


def add_weekly_sales(db, product_id, location_id, per_week, weeks=30):
    """Histórico de vendas estável: `per_week` unidades por semana nas últimas `weeks` semanas."""
    now = datetime.now(UTC)
    db.add(
        StockMovement(
            product_id=product_id,
            location_id=location_id,
            type=MovementType.IN.value,
            quantity=Decimal(per_week * weeks + 2),
            unit_cost=Decimal(1),
            reason="Compra",
            created_at=now - timedelta(weeks=weeks + 1),
        )
    )
    for w in range(weeks):
        db.add(
            StockMovement(
                product_id=product_id,
                location_id=location_id,
                type=MovementType.OUT.value,
                quantity=Decimal(-per_week),
                unit_cost=Decimal(1),
                reason="Vendas",
                created_at=now - timedelta(weeks=w, hours=1),
            )
        )
    db.commit()


def test_suggestions_and_generate_orders_grouped_by_supplier(client, db, op_headers, catalog):
    cd = catalog["cd"].id
    add_weekly_sales(db, catalog["rice"].id, cd, 10)  # fornecedor 1, saldo final 2
    add_weekly_sales(db, catalog["beans"].id, cd, 4)  # fornecedor 1, saldo final 2
    add_weekly_sales(db, catalog["soap"].id, cd, 6)  # fornecedor 2, saldo final 2

    suggestions = client.get("/api/replenishment/suggestions", headers=op_headers).json()
    by_sku = {s["sku"]: s for s in suggestions}
    assert set(by_sku) == {"ARR-1", "FEI-1", "SAB-1"}
    rice = by_sku["ARR-1"]
    assert rice["weekly_forecast"] == 10 and rice["on_hand"] == 2
    assert rice["reorder_point"] == 10  # 10/semana x 7 dias de prazo, sem erro de previsão
    assert rice["suggested_quantity"] == 18  # nível máximo 20 (prazo + 1 semana) - posição 2

    detail = client.get(f"/api/replenishment/products/{catalog['rice'].id}", headers=op_headers).json()
    assert detail["model"] == "holt"
    assert len([p for p in detail["series"] if p["forecast"] is not None]) == 8
    assert detail["series"][-1]["forecast"] == 10

    items = [{"product_id": s["product_id"], "quantity": s["suggested_quantity"]} for s in suggestions]
    r = client.post("/api/replenishment/purchase-orders", headers=op_headers, json={"items": items})
    assert r.status_code == 201, r.text
    orders = r.json()
    assert len(orders) == 2
    assert {o["supplier_name"]: len(o["items"]) for o in orders} == {"Fornecedor Um": 2, "Fornecedor Dois": 1}
    assert all(o["status"] == "draft" and o["location_code"] == "CD" for o in orders)
    soap_order = next(o for o in orders if o["supplier_name"] == "Fornecedor Dois")
    assert soap_order["items"][0]["unit_cost"] == 2.0  # custo de referência do produto


def test_sent_orders_count_as_stock_position(client, db, op_headers, catalog):
    add_weekly_sales(db, catalog["rice"].id, catalog["cd"].id, 10)
    order = client.post(
        "/api/purchase-orders",
        headers=op_headers,
        json={
            "supplier_id": catalog["s1"].id,
            "location_id": catalog["cd"].id,
            "items": [{"product_id": catalog["rice"].id, "quantity": 30, "unit_cost": 10}],
        },
    ).json()
    client.post(f"/api/purchase-orders/{order['id']}/send", headers=op_headers)
    suggestions = client.get("/api/replenishment/suggestions", headers=op_headers).json()
    assert "ARR-1" not in {s["sku"] for s in suggestions}
    every = client.get("/api/replenishment/suggestions", headers=op_headers, params={"only_needed": False}).json()
    rice = next(s for s in every if s["sku"] == "ARR-1")
    assert rice["on_order"] == 30 and rice["needs_order"] is False


def test_generate_orders_rejects_products_without_supplier(client, db, op_headers, catalog):
    client.patch(f"/api/products/{catalog['soap'].id}", headers=op_headers, json={"supplier_id": None})
    r = client.post(
        "/api/replenishment/purchase-orders",
        headers=op_headers,
        json={"items": [{"product_id": catalog["soap"].id, "quantity": 5}]},
    )
    assert r.status_code == 422
    assert "SAB-1" in r.json()["detail"]


def test_backtest_endpoint_reports_every_model(client, db, op_headers, catalog):
    add_weekly_sales(db, catalog["rice"].id, catalog["cd"].id, 10)
    r = client.get("/api/replenishment/backtest", headers=op_headers).json()
    assert r["selected_model"] == "holt"
    assert r["products"] == 1
    assert {m["model"] for m in r["models"]} == {"naive", "ma4", "ma8", "ses", "holt"}
    assert all(m["wape"] == 0 for m in r["models"])  # demanda constante: nenhum modelo erra
