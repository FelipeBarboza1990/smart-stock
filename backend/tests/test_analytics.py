from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.models import MovementType, Product, StockMovement
from app.services import analytics
from tests.conftest import entry, post_movement


def sell(client, headers, product_id, location_id, qty):
    r = post_movement(
        client, headers, type="saida", product_id=product_id, location_id=location_id, quantity=qty, reason="Venda"
    )
    assert r.status_code == 201, r.text


def test_abc_by_consumption_value(client, op_headers, catalog):
    cd = catalog["cd"].id
    # Consumo a custo: arroz 800, feijão 150, sabonete 50 (total 1000).
    entry(client, op_headers, catalog["rice"].id, cd, 100, 10)
    entry(client, op_headers, catalog["beans"].id, cd, 100, 5)
    entry(client, op_headers, catalog["soap"].id, cd, 100, 1)
    sell(client, op_headers, catalog["rice"].id, cd, 80)
    sell(client, op_headers, catalog["beans"].id, cd, 30)
    sell(client, op_headers, catalog["soap"].id, cd, 50)

    abc = client.get("/api/abc", headers=op_headers).json()
    assert abc["total_value"] == 1000
    assert [(i["sku"], i["abc_class"], i["consumption_value"]) for i in abc["items"]] == [
        ("ARR-1", "A", 800),
        ("FEI-1", "B", 150),
        ("SAB-1", "C", 50),
    ]
    assert abc["items"][1]["cumulative_share"] == 0.95
    assert [s["products"] for s in abc["summary"]] == [1, 1, 1]


def test_alerts_cover_out_of_stock_below_min_and_stale_items(db, client, op_headers, catalog):
    cd = catalog["cd"].id
    entry(client, op_headers, catalog["rice"].id, cd, 3, 10)  # mínimo 5 -> abaixo do mínimo
    # Sabonete com saldo, mas último movimento há 90 dias.
    db.add(
        StockMovement(
            product_id=catalog["soap"].id,
            location_id=cd,
            type=MovementType.IN.value,
            quantity=Decimal(40),
            unit_cost=Decimal(2),
            reason="Compra antiga",
            created_at=datetime.now(UTC) - timedelta(days=90),
        )
    )
    soap = db.get(Product, catalog["soap"].id)
    soap.avg_cost = Decimal(2)
    db.commit()

    alerts = client.get("/api/alerts", headers=op_headers, params={"inactive_days": 60}).json()
    found = {(a["type"], a["sku"]) for a in alerts}
    assert found == {("below_min", "ARR-1"), ("out_of_stock", "FEI-1"), ("no_movement", "SAB-1")}
    stale = next(a for a in alerts if a["type"] == "no_movement")
    assert "90 dias" in stale["message"] and "R$ 80,00" in stale["message"]
    relaxed = client.get("/api/alerts", headers=op_headers, params={"inactive_days": 120}).json()
    assert "no_movement" not in {a["type"] for a in relaxed}


def test_dashboard_indicators(client, op_headers, catalog):
    cd = catalog["cd"].id
    entry(client, op_headers, catalog["rice"].id, cd, 100, 10)
    sell(client, op_headers, catalog["rice"].id, cd, 45)
    entry(client, op_headers, catalog["beans"].id, cd, 4, 5)
    d = client.get("/api/dashboard", headers=op_headers).json()
    assert d["stock_value"] == 55 * 10 + 4 * 5
    assert (d["active_products"], d["below_min"], d["out_of_stock"]) == (3, 1, 1)
    this_month = d["monthly_flow"][-1]
    assert (this_month["entries_value"], this_month["exits_value"]) == (1020, 450)
    assert len(d["monthly_flow"]) == 12
    assert d["top_products"][0]["sku"] == "ARR-1" and d["top_products"][0]["quantity"] == 45
    # CMV 90 dias = 450 -> 5/dia; estoque 570 -> 114 dias de cobertura.
    assert d["coverage_days"] == 114.0
    assert d["turnover"] is not None and d["turnover"] > 0


def test_month_end_inventory_value_is_rebuilt_from_the_ledger(db, catalog):
    now = datetime(2026, 3, 15, 12, tzinfo=UTC)
    rice = catalog["rice"]

    def add(at, qty, cost, mtype):
        db.add(
            StockMovement(
                product_id=rice.id,
                location_id=catalog["cd"].id,
                type=mtype.value,
                quantity=Decimal(qty),
                unit_cost=Decimal(cost),
                reason="teste",
                created_at=at,
            )
        )

    add(datetime(2026, 1, 10, tzinfo=UTC), 100, 10, MovementType.IN)  # fim de jan: 1000
    add(datetime(2026, 2, 10, tzinfo=UTC), -50, 10, MovementType.OUT)  # fim de fev: 500
    add(datetime(2026, 3, 10, tzinfo=UTC), -25, 10, MovementType.OUT)  # agora: 250
    db.get(Product, rice.id).avg_cost = Decimal(10)
    db.commit()
    d = analytics.dashboard(db, now)
    # Meses antes de janeiro valem 0: média de 12 fins de mês = (1000 + 500 + 250) / 12.
    assert d["turnover"] == round(750 / (1750 / 12), 2)
