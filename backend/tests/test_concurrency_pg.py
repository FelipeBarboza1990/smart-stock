"""Concorrência real no PostgreSQL: várias saídas simultâneas do mesmo produto não podem negativar o saldo.

Sem a trava (`SELECT ... FOR UPDATE` em services/stock.py), cada transação leria o mesmo saldo 10, todas
aprovariam a saída de 3 e o saldo terminaria negativo. No SQLite o teste não se aplica (sem trava de linha).
"""

import threading
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Product, StockMovement, User
from app.services import BusinessRuleError
from app.services import stock as stock_service
from tests.conftest import IS_POSTGRES

pytestmark = pytest.mark.skipif(not IS_POSTGRES, reason="trava de linha só existe no PostgreSQL")


def _run_concurrently(workers: int, user_id: int, action) -> list[str]:
    """Roda `action` em `workers` threads, cada uma com a própria sessão, liberadas juntas por uma barreira."""
    barrier = threading.Barrier(workers)
    results: list[str] = []
    lock = threading.Lock()

    def worker(i: int) -> None:
        with SessionLocal() as session:
            user = session.get(User, user_id)
            barrier.wait()
            try:
                action(session, user, i)
                outcome = "ok"
            except BusinessRuleError:
                outcome = "rejected"
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


def test_concurrent_exits_never_make_stock_negative(db, catalog):
    operator = db.scalar(select(User).where(User.username == "operador"))
    pid, cd = catalog["rice"].id, catalog["cd"].id
    stock_service.register_entry(db, operator, pid, cd, Decimal(10), Decimal(5), "Saldo inicial")

    def exit_three(session, actor, _i):
        stock_service.register_exit(session, actor, pid, cd, Decimal(3), "Venda simultânea")

    results = _run_concurrently(8, operator.id, exit_three)

    assert results.count("ok") == 3
    assert results.count("rejected") == 5
    with SessionLocal() as check:
        balance = check.scalar(select(func.sum(StockMovement.quantity)).where(StockMovement.product_id == pid))
    assert balance == Decimal(1)


def test_concurrent_entries_keep_weighted_average_cost(db, catalog):
    operator = db.scalar(select(User).where(User.username == "operador"))
    pid, cd = catalog["beans"].id, catalog["cd"].id
    costs = [Decimal(c) for c in ("4", "6", "8", "10")]

    def enter(session, actor, i):
        stock_service.register_entry(session, actor, pid, cd, Decimal(5), costs[i], "Compra simultânea")

    assert _run_concurrently(4, operator.id, enter) == ["ok"] * 4
    with SessionLocal() as check:
        product = check.get(Product, pid)
        # Qualquer ordem de chegada produz a mesma média: (4+6+8+10) x 5 / 20 = 7.
        assert product.avg_cost == Decimal("7.0000")
