"""Backtest reproduzível da previsão de demanda com os dados de demonstração.

Cria um banco SQLite temporário, gera a seed com data de referência fixa (31/12/2026) e imprime a tabela de
erro de cada modelo em Markdown (é a tabela do README).

    python -m scripts.backtest
"""

import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

REFERENCE = datetime(2026, 12, 31, 12, tzinfo=UTC)


def pct(value: float, signed: bool = False) -> str:
    text = f"{value:+.1%}" if signed else f"{value:.1%}"
    return text.replace(".", ",")


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="smart-stock-backtest-"))
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp / 'backtest.db'}"

    from app.db import Base, SessionLocal, engine
    from app.seed import seed
    from app.services.replenishment import run_backtest

    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed(db, "backtest-only-password", REFERENCE)
        result = run_backtest(db, REFERENCE)

    print(
        f"Produtos avaliados: {result['products']} | histórico: {result['weeks_history']} semanas | "
        f"teste: últimas {result['test_weeks']} semanas (origem móvel) | modelo em uso: {result['selected_model']}\n"
    )
    print("| Modelo | WAPE semana seguinte | MAPE | Viés | WAPE no lead time |")
    print("|---|---|---|---|---|")
    for m in sorted(result["models"], key=lambda m: m["wape"]):
        cells = [pct(m["wape"]), pct(m["mape"]), pct(m["bias"], signed=True), pct(m["wape_lead_time"])]
        print(f"| {m['description']} (`{m['model']}`) | " + " | ".join(cells) + " |")
    engine.dispose()


if __name__ == "__main__":
    main()
