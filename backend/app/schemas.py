"""Contratos da API (Pydantic v2): validação de entrada e formato de saída."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, PlainSerializer, model_validator

from app.models import UNITS, PurchaseOrderStatus, Role


def _utc(value: datetime) -> datetime:
    # O SQLite devolve datas sem fuso; tudo é gravado em UTC.
    return value if value.tzinfo else value.replace(tzinfo=UTC)


# Decimal no banco (sem erro de arredondamento), número no JSON (mais simples para o front-end).
Num = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]
UtcDatetime = Annotated[datetime, AfterValidator(_utc)]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
UnitCost = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4)]
Reason = Annotated[str, Field(min_length=3, max_length=255)]
Unit = Literal[UNITS]  # type: ignore[valid-type]


class In(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


# --- autenticação e usuários ---------------------------------------------------------------------


class LoginIn(In):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class RefreshIn(In):
    refresh_token: str = Field(min_length=10, max_length=2000)


class UserOut(Out):
    id: int
    username: str
    full_name: str
    role: Role
    is_active: bool
    created_at: UtcDatetime


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int
    user: UserOut


class DemoUser(BaseModel):
    username: str
    role: Role


class DemoInfo(BaseModel):
    enabled: bool
    password: str | None = None
    users: list[DemoUser] = []


Username = Annotated[str, Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9._-]+$")]
Password = Annotated[str, Field(min_length=8, max_length=128)]


class UserCreate(In):
    username: Username
    full_name: str = Field(min_length=2, max_length=120)
    role: Role = Role.OPERATOR
    password: Password


class UserUpdate(In):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    role: Role | None = None
    is_active: bool | None = None
    password: Password | None = None


# --- cadastros ---------------------------------------------------------------------------------------


class CategoryIn(In):
    name: str = Field(min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=255)


class CategoryUpdate(In):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=255)


class CategoryOut(Out):
    id: int
    name: str
    description: str | None
    product_count: int = 0


class SupplierIn(In):
    name: str = Field(min_length=2, max_length=120)
    contact_name: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30, pattern=r"^[0-9()+\-\s]{8,30}$")
    is_active: bool = True


class SupplierUpdate(In):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    contact_name: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30, pattern=r"^[0-9()+\-\s]{8,30}$")
    is_active: bool | None = None


class SupplierOut(Out):
    id: int
    name: str
    contact_name: str | None
    email: str | None
    phone: str | None
    is_active: bool
    product_count: int = 0


class LocationIn(In):
    code: str = Field(min_length=2, max_length=20, pattern=r"^[A-Z0-9_-]+$")
    name: str = Field(min_length=2, max_length=80)
    is_active: bool = True


class LocationUpdate(In):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    is_active: bool | None = None


class LocationOut(Out):
    id: int
    code: str
    name: str
    is_active: bool


Sku = Annotated[str, Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")]


class ProductIn(In):
    sku: Sku
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    category_id: int | None = None
    supplier_id: int | None = None
    unit: Unit = "UN"
    cost: Money
    price: Money
    min_stock: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=3)] = Decimal("0")
    lead_time_days: int = Field(default=7, ge=0, le=365)
    is_active: bool = True


class ProductUpdate(In):
    sku: Sku | None = None
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    category_id: int | None = None
    supplier_id: int | None = None
    unit: Unit | None = None
    cost: Money | None = None
    price: Money | None = None
    min_stock: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=3)] | None = None
    lead_time_days: int | None = Field(default=None, ge=0, le=365)
    is_active: bool | None = None


StockStatus = Literal["ok", "below_min", "out_of_stock"]


class ProductOut(BaseModel):
    id: int
    sku: str
    name: str
    description: str | None
    category_id: int | None
    category_name: str | None
    supplier_id: int | None
    supplier_name: str | None
    unit: str
    cost: Num
    price: Num
    avg_cost: Num
    min_stock: Num
    lead_time_days: int
    is_active: bool
    on_hand: Num
    stock_value: Num
    status: StockStatus


class LocationBalance(BaseModel):
    location_id: int
    location_code: str
    location_name: str
    quantity: Num


class ProductDetail(ProductOut):
    balances: list[LocationBalance]
    on_order: Num


# --- movimentos --------------------------------------------------------------------------------------


class EntryIn(In):
    type: Literal["entrada"]
    product_id: int
    location_id: int
    quantity: Quantity
    unit_cost: UnitCost
    reason: Reason
    reference: str | None = Field(default=None, max_length=60)


class ExitIn(In):
    type: Literal["saida"]
    product_id: int
    location_id: int
    quantity: Quantity
    reason: Reason
    reference: str | None = Field(default=None, max_length=60)


class AdjustmentIn(In):
    """Ajuste por contagem física: informa a quantidade contada; a diferença vira o movimento."""

    type: Literal["ajuste"]
    product_id: int
    location_id: int
    counted_quantity: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=3)]
    reason: Reason


class TransferIn(In):
    type: Literal["transferencia"]
    product_id: int
    from_location_id: int
    to_location_id: int
    quantity: Quantity
    reason: Reason

    @model_validator(mode="after")
    def _different_locations(self):
        if self.from_location_id == self.to_location_id:
            raise ValueError("Origem e destino da transferência precisam ser diferentes.")
        return self


MovementIn = Annotated[EntryIn | ExitIn | AdjustmentIn | TransferIn, Field(discriminator="type")]


class MovementOut(BaseModel):
    id: int
    type: str
    product_id: int
    product_sku: str
    product_name: str
    location_id: int
    location_code: str
    quantity: Num
    unit_cost: Num
    reason: str
    reference: str | None
    purchase_order_id: int | None
    transfer_group: str | None
    user_id: int | None
    user_name: str | None
    created_at: UtcDatetime


class StockRow(BaseModel):
    product_id: int
    sku: str
    name: str
    category_name: str | None
    unit: str
    min_stock: Num
    avg_cost: Num
    by_location: dict[str, Num]
    on_hand: Num
    stock_value: Num
    status: StockStatus


# --- pedidos de compra ------------------------------------------------------------------------------


class PurchaseOrderItemIn(In):
    product_id: int
    quantity: Quantity
    unit_cost: UnitCost


def _unique_products(items: list[PurchaseOrderItemIn]) -> list[PurchaseOrderItemIn]:
    ids = [i.product_id for i in items]
    if len(ids) != len(set(ids)):
        raise ValueError("Cada produto pode aparecer só uma vez no pedido.")
    return items


OrderItems = Annotated[list[PurchaseOrderItemIn], Field(min_length=1, max_length=200), AfterValidator(_unique_products)]


class PurchaseOrderCreate(In):
    supplier_id: int
    location_id: int
    notes: str | None = Field(default=None, max_length=500)
    items: OrderItems


class PurchaseOrderUpdate(In):
    location_id: int | None = None
    notes: str | None = Field(default=None, max_length=500)
    items: OrderItems | None = None


class ReceiveItemIn(In):
    item_id: int
    quantity: Quantity


class ReceiveIn(In):
    items: Annotated[list[ReceiveItemIn], Field(min_length=1, max_length=200)]
    note: str | None = Field(default=None, max_length=200)


class PurchaseOrderItemOut(BaseModel):
    id: int
    product_id: int
    product_sku: str
    product_name: str
    unit: str
    quantity: Num
    quantity_received: Num
    unit_cost: Num
    total: Num


class PurchaseOrderOut(BaseModel):
    id: int
    number: str
    supplier_id: int
    supplier_name: str
    location_id: int
    location_code: str
    status: PurchaseOrderStatus
    notes: str | None
    created_by: str | None
    created_at: UtcDatetime
    sent_at: UtcDatetime | None
    received_at: UtcDatetime | None
    cancelled_at: UtcDatetime | None
    total: Num
    items: list[PurchaseOrderItemOut]


# --- reposição ----------------------------------------------------------------------------------------


class SuggestionOut(BaseModel):
    product_id: int
    sku: str
    name: str
    unit: str
    supplier_id: int | None
    supplier_name: str | None
    lead_time_days: int
    weekly_forecast: Num
    forecast_sigma: Num
    safety_stock: Num
    reorder_point: Num
    order_up_to: Num
    on_hand: Num
    on_order: Num
    min_stock: Num
    suggested_quantity: Num
    unit_cost: Num
    needs_order: bool
    reason: str
    attention: str | None = None


class ForecastPoint(BaseModel):
    week_start: date
    actual: Num | None
    fitted: Num | None
    forecast: Num | None


class ProductForecastOut(BaseModel):
    product_id: int
    model: str
    alpha: float
    series: list[ForecastPoint]
    suggestion: SuggestionOut


class GenerateItemIn(In):
    product_id: int
    quantity: Quantity


class GenerateOrdersIn(In):
    items: Annotated[list[GenerateItemIn], Field(min_length=1, max_length=500)]
    location_id: int | None = None


class ModelScore(BaseModel):
    model: str
    description: str
    wape: float
    mape: float
    bias: float
    wape_lead_time: float


class BacktestOut(BaseModel):
    weeks_history: int
    test_weeks: int
    products: int
    selected_model: str
    models: list[ModelScore]


# --- indicadores ------------------------------------------------------------------------------------


class AbcRow(BaseModel):
    product_id: int
    sku: str
    name: str
    consumption_value: Num
    share: float
    cumulative_share: float
    abc_class: Literal["A", "B", "C"]


class AbcSummary(BaseModel):
    abc_class: Literal["A", "B", "C"]
    products: int
    consumption_value: Num
    share: float


class AbcOut(BaseModel):
    days: int
    total_value: Num
    summary: list[AbcSummary]
    items: list[AbcRow]


class AlertOut(BaseModel):
    type: Literal["out_of_stock", "below_min", "no_movement"]
    product_id: int
    sku: str
    name: str
    on_hand: Num
    min_stock: Num
    last_movement_at: UtcDatetime | None
    message: str


class MonthlyFlow(BaseModel):
    month: str
    entries_value: Num
    exits_value: Num


class TopProduct(BaseModel):
    product_id: int
    sku: str
    name: str
    consumption_value: Num
    quantity: Num


class DashboardOut(BaseModel):
    stock_value: Num
    active_products: int
    below_min: int
    out_of_stock: int
    no_movement: int
    turnover: float | None
    coverage_days: float | None
    open_purchase_orders: int
    monthly_flow: list[MonthlyFlow]
    top_products: list[TopProduct]
    abc: list[AbcSummary]


class AuditOut(BaseModel):
    id: int
    user_name: str | None
    action: str
    entity: str
    entity_id: int | None
    details: dict | None
    created_at: UtcDatetime
