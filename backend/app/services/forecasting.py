"""Previsão de demanda semanal por produto e backtest dos modelos.

Demanda = saídas (`type = saida`) somadas por semana. Transferências e ajustes não são demanda.

Modelos comparados no backtest (todos com o mesmo histórico, sem olhar o futuro):
- naive: a próxima semana repete a última (linha de base);
- ma4 / ma8: média móvel de 4 ou 8 semanas;
- ses: suavização exponencial simples, alfa escolhido por produto no histórico de treino;
- holt: suavização com tendência amortecida (Holt damped), alfa/beta escolhidos no treino.

Com 12 meses de dados não há dois ciclos anuais: a sazonalidade anual não pode ser estimada com honestidade
(um índice sazonal sairia de uma única observação por mês). Os modelos adaptativos acompanham a mudança de nível
ao longo da estação. O modelo usado nas sugestões (`SELECTED_MODEL`) foi escolhido pelo menor WAPE no backtest;
o resultado está no README e pode ser recalculado em /api/replenishment/backtest ou `python -m scripts.backtest`.
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MovementType, StockMovement

WEEKS_HISTORY = 52
TEST_WEEKS = 12
MIN_TRAIN_WEEKS = 8
ALPHAS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8)
BETAS = (0.05, 0.1, 0.2, 0.3)
PHI = 0.9
SIGMA_WEEKS = 13

SELECTED_MODEL = "holt"


def as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


# --- séries -------------------------------------------------------------------------------------------


def weekly_demand(
    db: Session, end: datetime, weeks: int = WEEKS_HISTORY, product_ids: Sequence[int] | None = None
) -> tuple[list[date], dict[int, list[float]]]:
    """Demanda por semana nas `weeks` semanas que terminam em `end`. A última posição é a semana mais recente."""
    end = as_utc(end)
    start = end - timedelta(weeks=weeks)
    stmt = select(StockMovement.product_id, StockMovement.quantity, StockMovement.created_at).where(
        StockMovement.type == MovementType.OUT.value,
        StockMovement.created_at >= start,
        StockMovement.created_at < end,
    )
    if product_ids is not None:
        stmt = stmt.where(StockMovement.product_id.in_(list(product_ids)))
    series: dict[int, list[float]] = {}
    for product_id, quantity, created_at in db.execute(stmt):
        idx = (as_utc(created_at) - start).days // 7
        if 0 <= idx < weeks:
            series.setdefault(product_id, [0.0] * weeks)[idx] += float(-quantity)
    week_starts = [(start + timedelta(weeks=i)).date() for i in range(weeks)]
    return week_starts, series


def trim_leading_zeros(y: Sequence[float]) -> list[float]:
    """Produto cadastrado no meio do período: as semanas antes da primeira venda não são demanda zero."""
    for i, value in enumerate(y):
        if value > 0:
            return list(y[i:])
    return []


# --- modelos ------------------------------------------------------------------------------------------


@dataclass
class Fit:
    model: str
    forecast: Callable[[int], float]  # previsão h semanas à frente (h >= 1)
    fitted: list[float | None]  # previsão um passo à frente feita para cada semana do histórico
    alpha: float = 0.0

    def horizon_sum(self, h: int) -> float:
        return sum(self.forecast(k) for k in range(1, h + 1))


def _sse(y: Sequence[float], fitted: Sequence[float | None], skip: int = 2) -> float:
    return sum((a - f) ** 2 for a, f in zip(y[skip:], fitted[skip:], strict=True) if f is not None)


def _ses_run(y: Sequence[float], alpha: float) -> tuple[float, list[float | None]]:
    level = sum(y[:4]) / min(4, len(y))
    fitted: list[float | None] = []
    for value in y:
        fitted.append(level)
        level = alpha * value + (1 - alpha) * level
    return level, fitted


def fit_ses(y: Sequence[float]) -> Fit:
    best = min(ALPHAS, key=lambda a: _sse(y, _ses_run(y, a)[1]))
    level, fitted = _ses_run(y, best)
    return Fit("ses", lambda h: level, fitted, best)


def _holt_run(y: Sequence[float], alpha: float, beta: float) -> tuple[float, float, list[float | None]]:
    level, trend = y[0], (y[1] - y[0]) if len(y) > 1 else 0.0
    fitted: list[float | None] = []
    for value in y:
        fitted.append(max(0.0, level + PHI * trend))
        prev = level
        level = alpha * value + (1 - alpha) * (prev + PHI * trend)
        trend = beta * (level - prev) + (1 - beta) * PHI * trend
    return level, trend, fitted


def fit_holt(y: Sequence[float]) -> Fit:
    alpha, beta = min(((a, b) for a in ALPHAS for b in BETAS), key=lambda ab: _sse(y, _holt_run(y, ab[0], ab[1])[2]))
    level, trend, fitted = _holt_run(y, alpha, beta)

    def forecast(h: int) -> float:
        damp = sum(PHI**k for k in range(1, h + 1))
        return max(0.0, level + damp * trend)

    return Fit("holt", forecast, fitted, alpha)


def _moving_average(n: int) -> Callable[[Sequence[float]], Fit]:
    def fit(y: Sequence[float]) -> Fit:
        fitted: list[float | None] = [None if i == 0 else sum(y[max(0, i - n) : i]) / min(n, i) for i in range(len(y))]
        value = sum(y[-n:]) / min(n, len(y))
        return Fit(f"ma{n}", lambda h: value, fitted)

    return fit


def fit_naive(y: Sequence[float]) -> Fit:
    fitted: list[float | None] = [None, *y[:-1]]
    last = y[-1]
    return Fit("naive", lambda h: last, fitted)


MODELS: dict[str, tuple[str, Callable[[Sequence[float]], Fit]]] = {
    "naive": ("Ingênuo: repete a última semana (linha de base)", fit_naive),
    "ma4": ("Média móvel de 4 semanas", _moving_average(4)),
    "ma8": ("Média móvel de 8 semanas", _moving_average(8)),
    "ses": ("Suavização exponencial simples (alfa por produto)", fit_ses),
    "holt": ("Holt com tendência amortecida (alfa/beta por produto)", fit_holt),
}


def fit(y: Sequence[float], model: str = SELECTED_MODEL) -> Fit:
    if not y:
        return Fit(model, lambda h: 0.0, [], 0.0)
    if len(y) < MIN_TRAIN_WEEKS:
        # Histórico curto demais para ajustar parâmetros: média simples.
        mean = sum(y) / len(y)
        return Fit("mean", lambda h: mean, [None] * len(y))
    return MODELS[model][1](y)


def residual_sigma(y: Sequence[float], fitted: Sequence[float | None], window: int = SIGMA_WEEKS) -> float:
    """Desvio dos erros de previsão um passo à frente (RMSE) nas últimas `window` semanas.

    Janela recente: o erro de uma estação passada (ex.: Páscoa) não deve inflar o estoque de segurança de hoje.
    """
    start = max(2, len(y) - window)
    errors = [a - f for a, f in zip(y[start:], fitted[start:], strict=True) if f is not None]
    if len(errors) < 2:
        return math.sqrt(sum(y) / len(y)) if y else 0.0  # aproximação de Poisson
    return math.sqrt(sum(e * e for e in errors) / len(errors))


# --- backtest -----------------------------------------------------------------------------------------


@dataclass
class Score:
    model: str
    description: str
    wape: float
    mape: float
    bias: float
    wape_lead_time: float


def backtest(series: dict[int, list[float]], lead_weeks: dict[int, int], test_weeks: int = TEST_WEEKS) -> list[Score]:
    """Origem móvel: para cada uma das últimas `test_weeks` semanas, ajusta só com o passado e prevê.

    - WAPE/MAPE/viés: previsão da semana seguinte.
    - WAPE no lead time: demanda acumulada no prazo de entrega do produto (o que a reposição usa).
    """
    scores = []
    for name, (description, fitter) in MODELS.items():
        abs_err = actual_sum = bias_sum = 0.0
        ape: list[float] = []
        lt_abs = lt_actual = 0.0
        for product_id, raw in series.items():
            y = trim_leading_zeros(raw)
            n = len(y)
            if n < MIN_TRAIN_WEEKS + test_weeks:
                continue
            horizon = lead_weeks.get(product_id, 1)
            for t in range(n - test_weeks, n):
                model = fitter(y[:t])
                predicted, actual = model.forecast(1), y[t]
                abs_err += abs(actual - predicted)
                actual_sum += actual
                bias_sum += predicted - actual
                if actual > 0:
                    ape.append(abs(actual - predicted) / actual)
                if t + horizon <= n:
                    lt_abs += abs(sum(y[t : t + horizon]) - model.horizon_sum(horizon))
                    lt_actual += sum(y[t : t + horizon])
        scores.append(
            Score(
                model=name,
                description=description,
                wape=abs_err / actual_sum if actual_sum else 0.0,
                mape=sum(ape) / len(ape) if ape else 0.0,
                bias=bias_sum / actual_sum if actual_sum else 0.0,
                wape_lead_time=lt_abs / lt_actual if lt_actual else 0.0,
            )
        )
    return scores


def lead_time_weeks(lead_time_days: int) -> int:
    return max(1, math.ceil(lead_time_days / 7))
