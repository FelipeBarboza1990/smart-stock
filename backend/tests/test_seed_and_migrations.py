from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from alembic.config import Config
from sqlalchemy import func, inspect, select, text

from alembic import command
from app.db import Base, engine
from app.models import Product, PurchaseOrder, StockMovement, User
from app.seed import seed
from app.services.stock import dec

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = datetime(2026, 12, 31, 12, tzinfo=UTC)


def _summary(db):
    return (
        db.scalar(select(func.count(StockMovement.id))),
        dec(db.scalar(select(func.sum(StockMovement.quantity)))),
        sorted(db.execute(select(PurchaseOrder.status, func.count()).group_by(PurchaseOrder.status)).all()),
        [str(p.avg_cost) for p in db.scalars(select(Product).order_by(Product.sku))],
    )


def test_seed_is_deterministic_consistent_and_idempotent(db):
    assert seed(db, "senha-demo-123", REFERENCE) is True
    first = _summary(db)
    assert seed(db, "senha-demo-123", REFERENCE) is False  # banco já populado: não duplica

    movements = db.execute(
        select(
            StockMovement.product_id, StockMovement.location_id, StockMovement.quantity, StockMovement.unit_cost
        ).order_by(StockMovement.created_at, StockMovement.id)
    ).all()
    # Nenhum saldo fica negativo em nenhum momento do histórico.
    running: dict[tuple[int, int], Decimal] = defaultdict(Decimal)
    for pid, lid, qty, _ in movements:
        running[(pid, lid)] += qty
        assert running[(pid, lid)] >= 0
    # O valor do razão bate com saldo x custo médio (custo médio ponderado móvel coerente).
    for product in db.scalars(select(Product)):
        qty = sum((q for (pid, _), q in running.items() if pid == product.id), Decimal(0))
        ledger_value = sum((q * c for pid, _, q, c in movements if pid == product.id), Decimal(0))
        assert abs(ledger_value - qty * product.avg_cost) <= Decimal("0.05") * max(qty, 1), product.sku

    db.rollback()  # libera as travas de leitura antes de recriar as tabelas (PostgreSQL)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    db.expire_all()
    seed(db, "senha-demo-123", REFERENCE)
    assert _summary(db) == first
    assert db.scalar(select(func.count(User.id))) == 3


def test_migrations_build_the_same_schema_as_the_models():
    cfg = Config(str(ROOT / "alembic.ini"))
    Base.metadata.drop_all(engine)
    try:
        command.upgrade(cfg, "head")
        assert {"users", "products", "stock_movements", "purchase_orders", "audit_events"} <= set(
            inspect(engine).get_table_names()
        )
        command.check(cfg)  # falha se algum modelo mudou sem migração nova
        command.downgrade(cfg, "base")
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    finally:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
