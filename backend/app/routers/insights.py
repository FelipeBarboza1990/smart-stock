"""Reposição inteligente, dashboard, curva ABC, alertas e auditoria."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AuditEvent, User
from app.routers import PageParam, PageSizeParam, paginate
from app.routers.purchase_orders import order_out
from app.schemas import (
    AbcOut,
    AlertOut,
    AuditOut,
    BacktestOut,
    DashboardOut,
    GenerateOrdersIn,
    Page,
    ProductForecastOut,
    PurchaseOrderOut,
    SuggestionOut,
)
from app.security import current_user, require_admin
from app.services import analytics, replenishment
from app.services.forecasting import as_utc

router = APIRouter(prefix="/api")
InactiveDays = Annotated[int, Query(ge=7, le=365, description="Dias sem movimento para o alerta de produto parado")]


@router.get(
    "/replenishment/suggestions",
    response_model=list[SuggestionOut],
    tags=["reposição"],
    summary="Previsão, estoque de segurança, ponto de pedido e quantidade sugerida por produto",
)
def suggestions(only_needed: bool = True, db: Session = Depends(get_db), _: User = Depends(current_user)):
    return replenishment.suggestions(db, only_needed=only_needed)


@router.get(
    "/replenishment/products/{product_id}",
    response_model=ProductForecastOut,
    tags=["reposição"],
    summary="Histórico semanal, ajuste do modelo e previsão das próximas 8 semanas",
)
def product_forecast(product_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    return replenishment.product_forecast(db, product_id)


@router.post(
    "/replenishment/purchase-orders",
    response_model=list[PurchaseOrderOut],
    status_code=201,
    tags=["reposição"],
    summary="Gera pedidos de compra em rascunho, um por fornecedor",
)
def generate_orders(body: GenerateOrdersIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    orders = replenishment.generate_orders(db, user, [(i.product_id, i.quantity) for i in body.items], body.location_id)
    db.expire_all()
    return [order_out(o) for o in orders]


@router.get(
    "/replenishment/backtest",
    response_model=BacktestOut,
    tags=["reposição"],
    summary="Erro de previsão de cada modelo nas últimas 12 semanas (origem móvel)",
)
def backtest(db: Session = Depends(get_db), _: User = Depends(current_user)):
    return replenishment.run_backtest(db)


@router.get("/dashboard", response_model=DashboardOut, tags=["indicadores"], summary="Indicadores do estoque")
def dashboard(inactive_days: InactiveDays = 60, db: Session = Depends(get_db), _: User = Depends(current_user)):
    return analytics.dashboard(db, inactive_days=inactive_days)


@router.get("/abc", response_model=AbcOut, tags=["indicadores"], summary="Curva ABC por valor de consumo")
def abc(
    days: Annotated[int, Query(ge=30, le=730)] = 365, db: Session = Depends(get_db), _: User = Depends(current_user)
):
    return analytics.abc_classification(db, days)


@router.get("/alerts", response_model=list[AlertOut], tags=["indicadores"], summary="Alertas de estoque")
def alerts(inactive_days: InactiveDays = 60, db: Session = Depends(get_db), _: User = Depends(current_user)):
    return analytics.alerts(db, inactive_days)


@router.get("/audit", response_model=Page[AuditOut], tags=["auditoria"], summary="Trilha de auditoria (admin)")
def audit(
    entity: Annotated[str | None, Query(max_length=40)] = None,
    page: PageParam = 1,
    page_size: PageSizeParam = 50,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    stmt = select(AuditEvent).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
    if entity:
        stmt = stmt.where(AuditEvent.entity == entity)
    items, total = paginate(db, stmt, page, page_size)
    return {
        "items": [
            {
                "id": e.id,
                "user_name": e.user.full_name if e.user else None,
                "action": e.action,
                "entity": e.entity,
                "entity_id": e.entity_id,
                "details": e.details,
                "created_at": as_utc(e.created_at),
            }
            for e in items
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }
