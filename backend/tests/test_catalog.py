from tests.conftest import entry

PRODUCT = {
    "sku": "caf-500",
    "name": "Café 500 g",
    "unit": "PCT",
    "cost": 14.9,
    "price": 22.9,
    "min_stock": 12,
    "lead_time_days": 7,
}


def test_create_product_normalizes_sku_and_rejects_duplicates(client, op_headers, catalog):
    r = client.post("/api/products", headers=op_headers, json={**PRODUCT, "category_id": catalog["category"].id})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["sku"] == "CAF-500"
    assert body["category_name"] == "Mercearia"
    assert body["on_hand"] == 0 and body["status"] == "out_of_stock"
    assert [b["location_code"] for b in body["balances"]] == ["CD", "LOJA"]
    # SKU é único sem diferenciar maiúsculas.
    dup = client.post("/api/products", headers=op_headers, json={**PRODUCT, "sku": "CAF-500"})
    assert dup.status_code == 409


def test_product_validation(client, op_headers, catalog):
    cases = [
        {"price": -1},
        {"unit": "TONELADA"},
        {"lead_time_days": 400},
        {"sku": "com espaço"},
        {"name": ""},
        {"cost": 1.234},  # mais de 2 casas decimais
        {"category_id": 9999},
    ]
    for override in cases:
        r = client.post("/api/products", headers=op_headers, json={**PRODUCT, **override})
        assert r.status_code == 422, override
    extra = client.post("/api/products", headers=op_headers, json={**PRODUCT, "campo_inexistente": 1})
    assert extra.status_code == 422


def test_search_filters_and_pagination(client, op_headers, catalog):
    entry(client, op_headers, catalog["rice"].id, catalog["cd"].id, 20, 21.5)
    entry(client, op_headers, catalog["beans"].id, catalog["cd"].id, 3, 6.4)

    r = client.get("/api/products", headers=op_headers, params={"q": "arroz"})
    assert [p["sku"] for p in r.json()["items"]] == ["ARR-1"]

    r = client.get("/api/products", headers=op_headers, params={"supplier_id": catalog["s2"].id})
    assert [p["sku"] for p in r.json()["items"]] == ["SAB-1"]

    r = client.get("/api/products", headers=op_headers, params={"stock": "below_min"})
    assert [p["sku"] for p in r.json()["items"]] == ["FEI-1"]
    r = client.get("/api/products", headers=op_headers, params={"stock": "out_of_stock"})
    assert [p["sku"] for p in r.json()["items"]] == ["SAB-1"]

    page1 = client.get("/api/products", headers=op_headers, params={"page_size": 2, "sort": "sku"}).json()
    page2 = client.get("/api/products", headers=op_headers, params={"page_size": 2, "page": 2, "sort": "sku"}).json()
    assert page1["total"] == 3
    assert [p["sku"] for p in page1["items"] + page2["items"]] == ["ARR-1", "FEI-1", "SAB-1"]
    assert client.get("/api/products", headers=op_headers, params={"page_size": 500}).status_code == 422


def test_update_product_and_deactivate(client, op_headers, catalog):
    pid = catalog["soap"].id
    r = client.patch(f"/api/products/{pid}", headers=op_headers, json={"price": 3.49, "is_active": False})
    assert r.status_code == 200
    assert r.json()["price"] == 3.49 and r.json()["is_active"] is False
    assert client.patch(f"/api/products/{pid}", headers=op_headers, json={"sku": "arr-1"}).status_code == 409
    assert client.patch(f"/api/products/{pid}", headers=op_headers, json={"name": None}).status_code == 422
    active = client.get("/api/products", headers=op_headers, params={"active": True}).json()
    assert pid not in [p["id"] for p in active["items"]]


def test_delete_product_rules(client, admin_headers, op_headers, catalog):
    entry(client, op_headers, catalog["rice"].id, catalog["cd"].id, 1, 20)
    assert client.delete(f"/api/products/{catalog['soap'].id}", headers=op_headers).status_code == 403
    # Com histórico não exclui: o razão de estoque precisa continuar íntegro.
    assert client.delete(f"/api/products/{catalog['rice'].id}", headers=admin_headers).status_code == 409
    assert client.delete(f"/api/products/{catalog['soap'].id}", headers=admin_headers).status_code == 204
    assert client.get(f"/api/products/{catalog['soap'].id}", headers=admin_headers).status_code == 404


def test_categories_crud(client, admin_headers, op_headers, catalog):
    r = client.post("/api/categories", headers=op_headers, json={"name": "Bebidas", "description": "Águas"})
    assert r.status_code == 201
    assert client.post("/api/categories", headers=op_headers, json={"name": "bebidas"}).status_code == 409
    cats = client.get("/api/categories", headers=op_headers).json()
    assert {c["name"]: c["product_count"] for c in cats} == {"Bebidas": 0, "Mercearia": 3}
    assert client.delete(f"/api/categories/{catalog['category'].id}", headers=admin_headers).status_code == 409
    assert client.delete(f"/api/categories/{r.json()['id']}", headers=admin_headers).status_code == 204


def test_suppliers_crud_and_validation(client, admin_headers, op_headers, catalog):
    bad = client.post("/api/suppliers", headers=op_headers, json={"name": "X Ltda", "email": "não-é-email"})
    assert bad.status_code == 422
    r = client.post(
        "/api/suppliers",
        headers=op_headers,
        json={"name": "Novo Fornecedor", "email": "contato@novo.example", "phone": "(21) 99999-0000"},
    )
    assert r.status_code == 201
    listed = client.get("/api/suppliers", headers=op_headers, params={"q": "novo"}).json()
    assert listed["total"] == 1 and listed["items"][0]["product_count"] == 0
    upd = client.patch(f"/api/suppliers/{r.json()['id']}", headers=op_headers, json={"is_active": False})
    assert upd.json()["is_active"] is False
    assert client.delete(f"/api/suppliers/{catalog['s1'].id}", headers=admin_headers).status_code == 409
    assert client.delete(f"/api/suppliers/{r.json()['id']}", headers=admin_headers).status_code == 204


def test_locations_are_admin_managed(client, admin_headers, op_headers, catalog):
    body = {"code": "LOJA2", "name": "Loja Norte"}
    assert client.post("/api/locations", headers=op_headers, json=body).status_code == 403
    assert client.post("/api/locations", headers=admin_headers, json=body).status_code == 201
    assert client.post("/api/locations", headers=admin_headers, json=body).status_code == 409
    codes = [loc["code"] for loc in client.get("/api/locations", headers=op_headers).json()]
    assert codes == ["CD", "LOJA", "LOJA2"]


def test_changes_are_audited(client, admin_headers, op_headers, catalog):
    client.patch(f"/api/products/{catalog['rice'].id}", headers=op_headers, json={"min_stock": 8})
    events = client.get("/api/audit", headers=admin_headers, params={"entity": "product"}).json()["items"]
    assert events[0]["action"] == "update"
    assert events[0]["user_name"] == "Operador Teste"
    assert events[0]["details"] == {"min_stock": "8"}
    assert client.get("/api/audit", headers=op_headers).status_code == 403
