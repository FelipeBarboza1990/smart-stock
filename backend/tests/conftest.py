"""Fixtures compartilhadas.

Por padrão os testes usam SQLite em arquivo temporário. Para rodar contra PostgreSQL:
    TEST_DATABASE_URL=postgresql+psycopg://usuario:senha@localhost:5432/smartstock_test pytest
"""

import os
import tempfile
from decimal import Decimal
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="smart-stock-tests-"))
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp / 'test.db'}"
os.environ["SECRET_KEY"] = "test-secret-key-with-enough-length-0123456789"
os.environ["DEMO_MODE"] = "false"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Category, Location, Product, Role, Supplier, User  # noqa: E402
from app.security import hash_password, login_limiter  # noqa: E402

PASSWORD = "senha-de-teste-123"
IS_POSTGRES = engine.dialect.name == "postgresql"


@pytest.fixture(autouse=True)
def _clean_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    login_limiter._hits.clear()
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def users(db):
    pwd = hash_password(PASSWORD, rounds=4)
    admin = User(username="admin", full_name="Admin Teste", role=Role.ADMIN.value, password_hash=pwd)
    operator = User(username="operador", full_name="Operador Teste", role=Role.OPERATOR.value, password_hash=pwd)
    db.add_all([admin, operator])
    db.commit()
    return {"admin": admin, "operator": operator}


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def login(client: TestClient, username: str, password: str = PASSWORD) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def bearer(client: TestClient, username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {login(client, username)['access_token']}"}


@pytest.fixture
def admin_headers(client, users):
    return bearer(client, "admin")


@pytest.fixture
def op_headers(client, users):
    return bearer(client, "operador")


@pytest.fixture
def catalog(db, users):
    """Dois locais, uma categoria, dois fornecedores e três produtos sem saldo."""
    cd = Location(code="CD", name="Depósito Central")
    store = Location(code="LOJA", name="Loja")
    category = Category(name="Mercearia")
    s1 = Supplier(name="Fornecedor Um")
    s2 = Supplier(name="Fornecedor Dois")
    db.add_all([cd, store, category, s1, s2])
    db.flush()

    def product(sku, name, supplier, min_stock="0", lead=7, cost="10.00"):
        return Product(
            sku=sku,
            name=name,
            category_id=category.id,
            supplier_id=supplier.id if supplier else None,
            unit="UN",
            cost=Decimal(cost),
            price=Decimal("15.00"),
            min_stock=Decimal(min_stock),
            lead_time_days=lead,
        )

    rice = product("ARR-1", "Arroz 5 kg", s1, min_stock="5")
    beans = product("FEI-1", "Feijão 1 kg", s1, min_stock="10")
    soap = product("SAB-1", "Sabonete", s2, cost="2.00")
    db.add_all([rice, beans, soap])
    db.commit()
    return {
        "cd": cd,
        "store": store,
        "category": category,
        "s1": s1,
        "s2": s2,
        "rice": rice,
        "beans": beans,
        "soap": soap,
    }


def post_movement(client: TestClient, headers: dict, **body):
    return client.post("/api/movements", headers=headers, json=body)


def entry(client, headers, product_id, location_id, quantity, unit_cost, reason="Compra de teste"):
    r = post_movement(
        client,
        headers,
        type="entrada",
        product_id=product_id,
        location_id=location_id,
        quantity=quantity,
        unit_cost=unit_cost,
        reason=reason,
    )
    assert r.status_code == 201, r.text
    return r.json()
