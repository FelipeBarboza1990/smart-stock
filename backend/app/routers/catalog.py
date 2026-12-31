"""Cadastros: categorias, fornecedores, locais e produtos."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import record
from app.db import get_db
from app.models import Category, Location, Product, PurchaseOrderItem, StockMovement, Supplier, User
from app.routers import PageParam, PageSizeParam, paginate
from app.schemas import (
    CategoryIn,
    CategoryOut,
    CategoryUpdate,
    LocationIn,
    LocationOut,
    LocationUpdate,
    Page,
    ProductDetail,
    ProductIn,
    ProductOut,
    ProductUpdate,
    StockStatus,
    SupplierIn,
    SupplierOut,
    SupplierUpdate,
)
from app.security import current_user, require_admin
from app.services.stock import ZERO, balances, money, on_order_by_product, stock_status

router = APIRouter(prefix="/api")


def _get(db: Session, model, obj_id: int, message: str):
    obj = db.get(model, obj_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, message)
    return obj


def _apply(obj, changes: dict) -> None:
    for field, value in changes.items():
        setattr(obj, field, value)


def _jsonable(changes: dict) -> dict:
    return {k: (v if isinstance(v, (str, int, bool, type(None))) else str(v)) for k, v in changes.items()}


def _name_taken(db: Session, model, name: str, exclude_id: int | None = None) -> bool:
    stmt = select(model.id).where(func.lower(model.name) == name.lower())
    if exclude_id is not None:
        stmt = stmt.where(model.id != exclude_id)
    return db.scalar(stmt) is not None


# --- categorias -----------------------------------------------------------------------------------------


@router.get("/categories", response_model=list[CategoryOut], tags=["cadastros"], summary="Lista categorias")
def list_categories(db: Session = Depends(get_db), _: User = Depends(current_user)):
    counts = dict(db.execute(select(Product.category_id, func.count()).group_by(Product.category_id)).all())
    return [
        CategoryOut(id=c.id, name=c.name, description=c.description, product_count=counts.get(c.id, 0))
        for c in db.scalars(select(Category).order_by(Category.name))
    ]


@router.post("/categories", response_model=CategoryOut, status_code=201, tags=["cadastros"], summary="Cria categoria")
def create_category(body: CategoryIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if _name_taken(db, Category, body.name):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe uma categoria com esse nome.")
    category = Category(**body.model_dump())
    db.add(category)
    db.flush()
    record(db, user, "create", "category", category.id, {"nome": category.name})
    db.commit()
    return CategoryOut.model_validate(category)


@router.patch("/categories/{category_id}", response_model=CategoryOut, tags=["cadastros"], summary="Altera categoria")
def update_category(
    category_id: int, body: CategoryUpdate, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    category = _get(db, Category, category_id, "Categoria não encontrada.")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name") and _name_taken(db, Category, changes["name"], category.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe uma categoria com esse nome.")
    _apply(category, {k: v for k, v in changes.items() if v is not None or k == "description"})
    record(db, user, "update", "category", category.id, _jsonable(changes))
    db.commit()
    return CategoryOut.model_validate(category)


@router.delete(
    "/categories/{category_id}", status_code=204, tags=["cadastros"], summary="Exclui categoria sem produtos"
)
def delete_category(category_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    category = _get(db, Category, category_id, "Categoria não encontrada.")
    if db.scalar(select(Product.id).where(Product.category_id == category_id).limit(1)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Categoria em uso por produtos: mova os produtos antes.")
    record(db, admin, "delete", "category", category.id, {"nome": category.name})
    db.delete(category)
    db.commit()


# --- fornecedores ---------------------------------------------------------------------------------------


def _supplier_out(db: Session, suppliers: list[Supplier]) -> list[SupplierOut]:
    ids = [s.id for s in suppliers]
    counts = dict(
        db.execute(
            select(Product.supplier_id, func.count()).where(Product.supplier_id.in_(ids)).group_by(Product.supplier_id)
        ).all()
    )
    return [
        SupplierOut.model_validate(s, from_attributes=True).model_copy(update={"product_count": counts.get(s.id, 0)})
        for s in suppliers
    ]


@router.get("/suppliers", response_model=Page[SupplierOut], tags=["cadastros"], summary="Lista fornecedores")
def list_suppliers(
    q: Annotated[str | None, Query(max_length=100, description="Busca por nome ou contato")] = None,
    active: bool | None = None,
    page: PageParam = 1,
    page_size: PageSizeParam = 50,
    db: Session = Depends(get_db),
    _: User = Depends(current_user),
):
    stmt = select(Supplier).order_by(Supplier.name)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(Supplier.name).like(like) | func.lower(Supplier.contact_name).like(like))
    if active is not None:
        stmt = stmt.where(Supplier.is_active.is_(active))
    items, total = paginate(db, stmt, page, page_size)
    return {"items": _supplier_out(db, items), "total": total, "page": page, "page_size": page_size}


@router.post("/suppliers", response_model=SupplierOut, status_code=201, tags=["cadastros"], summary="Cria fornecedor")
def create_supplier(body: SupplierIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if _name_taken(db, Supplier, body.name):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um fornecedor com esse nome.")
    supplier = Supplier(**body.model_dump())
    db.add(supplier)
    db.flush()
    record(db, user, "create", "supplier", supplier.id, {"nome": supplier.name})
    db.commit()
    return _supplier_out(db, [supplier])[0]


@router.patch("/suppliers/{supplier_id}", response_model=SupplierOut, tags=["cadastros"], summary="Altera fornecedor")
def update_supplier(
    supplier_id: int, body: SupplierUpdate, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    supplier = _get(db, Supplier, supplier_id, "Fornecedor não encontrado.")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name") and _name_taken(db, Supplier, changes["name"], supplier.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um fornecedor com esse nome.")
    for required in ("name", "is_active"):
        if required in changes and changes[required] is None:
            changes.pop(required)
    _apply(supplier, changes)
    record(db, user, "update", "supplier", supplier.id, _jsonable(changes))
    db.commit()
    return _supplier_out(db, [supplier])[0]


@router.delete(
    "/suppliers/{supplier_id}", status_code=204, tags=["cadastros"], summary="Exclui fornecedor sem vínculos"
)
def delete_supplier(supplier_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    supplier = _get(db, Supplier, supplier_id, "Fornecedor não encontrado.")
    if db.scalar(select(Product.id).where(Product.supplier_id == supplier_id).limit(1)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Fornecedor vinculado a produtos: desative em vez de excluir.")
    record(db, admin, "delete", "supplier", supplier.id, {"nome": supplier.name})
    db.delete(supplier)
    db.commit()  # pedidos de compra existentes bloqueiam pela chave estrangeira (409)


# --- locais ----------------------------------------------------------------------------------------------


@router.get("/locations", response_model=list[LocationOut], tags=["cadastros"], summary="Lista locais de estoque")
def list_locations(db: Session = Depends(get_db), _: User = Depends(current_user)):
    return db.scalars(select(Location).order_by(Location.id)).all()


@router.post("/locations", response_model=LocationOut, status_code=201, tags=["cadastros"], summary="Cria local")
def create_location(body: LocationIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if db.scalar(select(Location.id).where(Location.code == body.code)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um local com esse código.")
    location = Location(**body.model_dump())
    db.add(location)
    db.flush()
    record(db, admin, "create", "location", location.id, {"codigo": location.code})
    db.commit()
    return location


@router.patch("/locations/{location_id}", response_model=LocationOut, tags=["cadastros"], summary="Altera local")
def update_location(
    location_id: int, body: LocationUpdate, db: Session = Depends(get_db), admin: User = Depends(require_admin)
):
    location = _get(db, Location, location_id, "Local não encontrado.")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    _apply(location, changes)
    record(db, admin, "update", "location", location.id, _jsonable(changes))
    db.commit()
    return location


# --- produtos --------------------------------------------------------------------------------------------


def product_out(product: Product, on_hand, detail: dict | None = None) -> dict:
    data = {
        "id": product.id,
        "sku": product.sku,
        "name": product.name,
        "description": product.description,
        "category_id": product.category_id,
        "category_name": product.category.name if product.category else None,
        "supplier_id": product.supplier_id,
        "supplier_name": product.supplier.name if product.supplier else None,
        "unit": product.unit,
        "cost": product.cost,
        "price": product.price,
        "avg_cost": product.avg_cost,
        "min_stock": product.min_stock,
        "lead_time_days": product.lead_time_days,
        "is_active": product.is_active,
        "on_hand": on_hand,
        "stock_value": money(on_hand * product.avg_cost),
        "status": stock_status(on_hand, product.min_stock),
    }
    return {**data, **(detail or {})}


def _check_refs(db: Session, category_id: int | None, supplier_id: int | None) -> None:
    if category_id is not None and db.get(Category, category_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Categoria informada não existe.")
    if supplier_id is not None and db.get(Supplier, supplier_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Fornecedor informado não existe.")


def _sku_taken(db: Session, sku: str, exclude_id: int | None = None) -> bool:
    stmt = select(Product.id).where(func.upper(Product.sku) == sku.upper())
    if exclude_id is not None:
        stmt = stmt.where(Product.id != exclude_id)
    return db.scalar(stmt) is not None


SortField = Literal["name", "sku", "price", "-price", "created_at", "-created_at"]
SORTS = {
    "name": Product.name.asc(),
    "sku": Product.sku.asc(),
    "price": Product.price.asc(),
    "-price": Product.price.desc(),
    "created_at": Product.created_at.asc(),
    "-created_at": Product.created_at.desc(),
}


@router.get("/products", response_model=Page[ProductOut], tags=["produtos"], summary="Lista produtos com filtros")
def list_products(
    q: Annotated[str | None, Query(max_length=100, description="Busca por SKU ou nome")] = None,
    category_id: int | None = None,
    supplier_id: int | None = None,
    active: bool | None = None,
    stock: Annotated[StockStatus | None, Query(description="Situação do estoque")] = None,
    sort: SortField = "name",
    page: PageParam = 1,
    page_size: PageSizeParam = 20,
    db: Session = Depends(get_db),
    _: User = Depends(current_user),
):
    stmt = select(Product).order_by(SORTS[sort], Product.id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(Product.name).like(like) | func.lower(Product.sku).like(like))
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if supplier_id is not None:
        stmt = stmt.where(Product.supplier_id == supplier_id)
    if active is not None:
        stmt = stmt.where(Product.is_active.is_(active))

    if stock is None:
        items, total = paginate(db, stmt, page, page_size)
        on_hand = _on_hand(db, [p.id for p in items])
    else:
        # A situação depende do saldo (derivado do razão): filtra depois de calcular.
        products = db.scalars(stmt).unique().all()
        on_hand = _on_hand(db, [p.id for p in products])
        matching = [p for p in products if stock_status(on_hand.get(p.id, ZERO), p.min_stock) == stock]
        total = len(matching)
        items = matching[(page - 1) * page_size : page * page_size]
    return {
        "items": [product_out(p, on_hand.get(p.id, ZERO)) for p in items],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def _on_hand(db: Session, ids: list[int]) -> dict:
    totals: dict[int, object] = {}
    for (pid, _lid), qty in balances(db, ids).items():
        totals[pid] = totals.get(pid, ZERO) + qty
    return totals


def _detail(db: Session, product: Product) -> dict:
    bal = balances(db, [product.id])
    locations = db.scalars(select(Location).order_by(Location.id)).all()
    balances_out = [
        {
            "location_id": loc.id,
            "location_code": loc.code,
            "location_name": loc.name,
            "quantity": bal.get((product.id, loc.id), ZERO),
        }
        for loc in locations
    ]
    on_hand = sum((b["quantity"] for b in balances_out), ZERO)
    return product_out(
        product,
        on_hand,
        {"balances": balances_out, "on_order": on_order_by_product(db).get(product.id, ZERO)},
    )


@router.get("/products/{product_id}", response_model=ProductDetail, tags=["produtos"], summary="Produto com saldos")
def get_product(product_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    product = _get(db, Product, product_id, "Produto não encontrado.")
    return _detail(db, product)


@router.post("/products", response_model=ProductDetail, status_code=201, tags=["produtos"], summary="Cria produto")
def create_product(body: ProductIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if _sku_taken(db, body.sku):
        raise HTTPException(status.HTTP_409_CONFLICT, f"O SKU {body.sku.upper()} já está cadastrado.")
    _check_refs(db, body.category_id, body.supplier_id)
    data = body.model_dump()
    data["sku"] = data["sku"].upper()
    product = Product(**data)
    db.add(product)
    db.flush()
    record(db, user, "create", "product", product.id, {"sku": product.sku})
    db.commit()
    db.refresh(product)
    return _detail(db, product)


@router.patch("/products/{product_id}", response_model=ProductDetail, tags=["produtos"], summary="Altera produto")
def update_product(
    product_id: int, body: ProductUpdate, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    product = _get(db, Product, product_id, "Produto não encontrado.")
    changes = body.model_dump(exclude_unset=True)
    for required in ("sku", "name", "unit", "cost", "price", "min_stock", "lead_time_days", "is_active"):
        if required in changes and changes[required] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"O campo {required} não pode ser vazio.")
    if "sku" in changes:
        changes["sku"] = changes["sku"].upper()
        if _sku_taken(db, changes["sku"], product.id):
            raise HTTPException(status.HTTP_409_CONFLICT, f"O SKU {changes['sku']} já está cadastrado.")
    _check_refs(db, changes.get("category_id"), changes.get("supplier_id"))
    _apply(product, changes)
    record(db, user, "update", "product", product.id, _jsonable(changes))
    db.commit()
    db.refresh(product)
    return _detail(db, product)


@router.delete("/products/{product_id}", status_code=204, tags=["produtos"], summary="Exclui produto sem histórico")
def delete_product(product_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    product = _get(db, Product, product_id, "Produto não encontrado.")
    used = db.scalar(select(StockMovement.id).where(StockMovement.product_id == product_id).limit(1)) or db.scalar(
        select(PurchaseOrderItem.id).where(PurchaseOrderItem.product_id == product_id).limit(1)
    )
    if used:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Produto com movimentos ou pedidos não pode ser excluído: desative-o."
        )
    record(db, admin, "delete", "product", product.id, {"sku": product.sku})
    db.delete(product)
    db.commit()
