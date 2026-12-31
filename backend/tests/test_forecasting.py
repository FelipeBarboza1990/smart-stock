import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.models import Location, MovementType, Product, StockMovement
from app.services import forecasting as fc
from app.services.replenishment import Z_SERVICE_LEVEL, compute


def test_models_on_known_series():
    flat = [10.0] * 20
    for name in fc.MODELS:
        assert fc.MODELS[name][1](flat).forecast(1) == pytest.approx(10.0), name
    trend = [float(i) for i in range(1, 21)]
    assert fc.fit_naive(trend).forecast(3) == 20
    assert fc.MODELS["ma4"][1](trend).forecast(1) == pytest.approx(18.5)
    # Holt acompanha a tendência; a suavização simples fica para trás.
    assert fc.fit_holt(trend).forecast(1) > fc.fit_ses(trend).forecast(1)
    assert fc.fit_holt(trend).forecast(1) == pytest.approx(21, abs=1.5)


def test_short_or_empty_history_falls_back_to_mean():
    assert fc.fit([2.0, 4.0, 6.0]).forecast(1) == pytest.approx(4.0)
    assert fc.fit([]).forecast(1) == 0.0
    assert fc.trim_leading_zeros([0, 0, 3, 0, 5]) == [3, 0, 5]
    assert fc.trim_leading_zeros([0, 0]) == []


def test_backtest_scores_naive_model_exactly():
    # Série alternando 10 e 20: o ingênuo erra 10 em toda semana do teste.
    series = {1: [10.0, 20.0] * 12}
    scores = {s.model: s for s in fc.backtest(series, {1: 1}, test_weeks=4)}
    naive = scores["naive"]
    assert naive.wape == pytest.approx(40 / 60)  # erros 10+10+10+10 sobre demanda 10+20+10+20
    assert naive.mape == pytest.approx((1.0 + 0.5 + 1.0 + 0.5) / 4)
    assert scores["ma4"].wape < naive.wape  # a média de 4 semanas acerta o nível 15


def test_reorder_point_and_suggested_quantity():
    product = Product(id=1, sku="X", name="X", unit="UN", lead_time_days=14, min_stock=Decimal(0), is_active=True)
    product.cost = Decimal("2")
    history = [10.0] * 30  # demanda estável: previsão 10/semana, erro zero
    s, _ = compute(product, history, on_hand=Decimal(5), on_order=Decimal(0))
    assert float(s["weekly_forecast"]) == pytest.approx(10)
    assert float(s["safety_stock"]) == 0
    assert float(s["reorder_point"]) == pytest.approx(20)  # 10/semana x 2 semanas
    assert float(s["order_up_to"]) == pytest.approx(30)  # cobre prazo + 1 semana de revisão
    assert s["needs_order"] is True and s["suggested_quantity"] == 25

    s, _ = compute(product, history, on_hand=Decimal(5), on_order=Decimal(20))
    assert s["needs_order"] is False and s["suggested_quantity"] == 0  # o pedido em trânsito já cobre


def test_safety_stock_grows_with_demand_variability_and_lead_time():
    product = Product(id=1, sku="X", name="X", unit="UN", lead_time_days=7, min_stock=Decimal(0), is_active=True)
    product.cost = Decimal("1")
    noisy = [5.0, 15.0] * 15
    s7, model = compute(product, noisy, Decimal(0), Decimal(0))
    sigma = fc.residual_sigma(fc.trim_leading_zeros(noisy), model.fitted)
    assert float(s7["safety_stock"]) == pytest.approx(Z_SERVICE_LEVEL * sigma, abs=0.01)
    product.lead_time_days = 28
    s28, _ = compute(product, noisy, Decimal(0), Decimal(0))
    assert float(s28["safety_stock"]) == pytest.approx(float(s7["safety_stock"]) * math.sqrt(4), abs=0.02)


def test_seasonal_peak_is_flagged_for_review():
    product = Product(
        id=1, sku="P", name="Panetone", unit="UN", lead_time_days=14, min_stock=Decimal(0), is_active=True
    )
    product.cost = Decimal("10")
    history = [1.0] * 44 + [5, 10, 20, 40, 60, 80, 100, 120]
    s, _ = compute(product, history, Decimal(0), Decimal(0))
    assert s["needs_order"] is True
    assert "pico sazonal" in s["attention"]


def test_weekly_demand_buckets_only_exits(db, catalog):
    now = datetime(2026, 6, 30, 12, tzinfo=UTC)
    rice = catalog["rice"]
    cd = db.get(Location, catalog["cd"].id)

    def add(days_ago, qty, mtype):
        db.add(
            StockMovement(
                product_id=rice.id,
                location_id=cd.id,
                type=mtype.value,
                quantity=Decimal(qty),
                unit_cost=Decimal(1),
                reason="teste",
                created_at=now - timedelta(days=days_ago),
            )
        )

    add(400, 100, MovementType.IN)
    add(1, -3, MovementType.OUT)
    add(2, -2, MovementType.OUT)
    add(8, -7, MovementType.OUT)
    add(3, -50, MovementType.TRANSFER)  # transferência não é demanda
    add(400, -9, MovementType.OUT)  # fora da janela de 52 semanas
    db.commit()
    weeks, series = fc.weekly_demand(db, now)
    assert len(weeks) == 52
    assert series[rice.id][-1] == 5
    assert series[rice.id][-2] == 7
    assert sum(series[rice.id]) == 12
