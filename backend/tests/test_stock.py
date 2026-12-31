from decimal import Decimal

from app.services.stock import next_average_cost
from tests.conftest import entry, post_movement


def balances(client, headers, product_id):
    detail = client.get(f"/api/products/{product_id}", headers=headers).json()
    return {b["location_code"]: b["quantity"] for b in detail["balances"]}, detail


def test_moving_average_cost_formula():
    assert next_average_cost(Decimal(0), Decimal(0), Decimal(10), Decimal("5")) == Decimal("5.0000")
    assert next_average_cost(Decimal(10), Decimal("5"), Decimal(10), Decimal("8")) == Decimal("6.5000")
    assert next_average_cost(Decimal(3), Decimal("10"), Decimal(1), Decimal("2")) == Decimal("8.0000")


def test_entries_update_average_cost_and_exits_keep_it(client, op_headers, catalog):
    pid, cd = catalog["rice"].id, catalog["cd"].id
    entry(client, op_headers, pid, cd, 10, 5)
    entry(client, op_headers, pid, cd, 10, 8)
    out = post_movement(
        client, op_headers, type="saida", product_id=pid, location_id=cd, quantity=4, reason="Venda balcão"
    )
    assert out.status_code == 201
    assert out.json()[0]["quantity"] == -4
    assert out.json()[0]["unit_cost"] == 6.5  # a saída é valorizada pelo custo médio
    bal, detail = balances(client, op_headers, pid)
    assert bal == {"CD": 16, "LOJA": 0}
    assert detail["avg_cost"] == 6.5
    assert detail["stock_value"] == 104.0


def test_exit_cannot_make_stock_negative(client, op_headers, catalog):
    pid, cd = catalog["rice"].id, catalog["cd"].id
    entry(client, op_headers, pid, cd, 3, 5)
    r = post_movement(client, op_headers, type="saida", product_id=pid, location_id=cd, quantity=5, reason="Venda")
    assert r.status_code == 409
    assert "Saldo insuficiente" in r.json()["detail"]
    assert "disponível 3" in r.json()["detail"]
    # Saldo de outro local não conta: o saldo é por local.
    r = post_movement(
        client, op_headers, type="saida", product_id=pid, location_id=catalog["store"].id, quantity=1, reason="Venda"
    )
    assert r.status_code == 409
    movements = client.get("/api/movements", headers=op_headers, params={"product_id": pid}).json()
    assert movements["total"] == 1


def test_adjustment_by_physical_count(client, op_headers, catalog):
    pid, cd = catalog["beans"].id, catalog["cd"].id
    entry(client, op_headers, pid, cd, 20, 6)
    r = post_movement(
        client, op_headers, type="ajuste", product_id=pid, location_id=cd, counted_quantity=17, reason="Inventário"
    )
    assert r.status_code == 201
    assert r.json()[0]["quantity"] == -3 and r.json()[0]["type"] == "ajuste"
    r = post_movement(
        client, op_headers, type="ajuste", product_id=pid, location_id=cd, counted_quantity=17, reason="Recontagem"
    )
    assert r.status_code == 422
    r = post_movement(
        client, op_headers, type="ajuste", product_id=pid, location_id=cd, counted_quantity=25, reason="Achado"
    )
    assert r.json()[0]["quantity"] == 8
    assert balances(client, op_headers, pid)[0]["CD"] == 25


def test_transfer_moves_between_locations(client, op_headers, catalog):
    pid, cd, store = catalog["rice"].id, catalog["cd"].id, catalog["store"].id
    entry(client, op_headers, pid, cd, 10, 5)
    body = {"type": "transferencia", "product_id": pid, "from_location_id": cd, "to_location_id": store}
    r = post_movement(client, op_headers, **body, quantity=4, reason="Reposição da loja")
    assert r.status_code == 201
    out_line, in_line = r.json()
    assert out_line["transfer_group"] == in_line["transfer_group"]
    assert (out_line["quantity"], in_line["quantity"]) == (-4, 4)
    bal, detail = balances(client, op_headers, pid)
    assert bal == {"CD": 6, "LOJA": 4}
    assert detail["on_hand"] == 10 and detail["avg_cost"] == 5
    assert post_movement(client, op_headers, **body, quantity=7, reason="Demais").status_code == 409
    same = {**body, "to_location_id": cd}
    assert post_movement(client, op_headers, **same, quantity=1, reason="Mesmo local").status_code == 422


def test_movement_validation(client, op_headers, catalog):
    pid, cd = catalog["rice"].id, catalog["cd"].id
    base = {"type": "entrada", "product_id": pid, "location_id": cd, "unit_cost": 1, "reason": "Compra"}
    assert post_movement(client, op_headers, **base, quantity=0).status_code == 422
    assert post_movement(client, op_headers, **base, quantity=-1).status_code == 422
    assert post_movement(client, op_headers, **{**base, "reason": ""}, quantity=1).status_code == 422
    assert post_movement(client, op_headers, **{**base, "type": "roubo"}, quantity=1).status_code == 422
    assert post_movement(client, op_headers, **{**base, "product_id": 999}, quantity=1).status_code == 404
    assert post_movement(client, op_headers, **{**base, "location_id": 999}, quantity=1).status_code == 404
    client.patch(f"/api/products/{pid}", headers=op_headers, json={"is_active": False})
    assert post_movement(client, op_headers, **base, quantity=1).status_code == 422


def test_movement_history_is_an_audit_trail(client, op_headers, admin_headers, catalog):
    pid, cd = catalog["rice"].id, catalog["cd"].id
    entry(client, op_headers, pid, cd, 5, 5, reason="NF 123 do fornecedor")
    post_movement(client, admin_headers, type="saida", product_id=pid, location_id=cd, quantity=2, reason="Uso interno")
    items = client.get("/api/movements", headers=op_headers).json()["items"]
    assert [(m["type"], m["user_name"], m["reason"]) for m in items] == [
        ("saida", "Admin Teste", "Uso interno"),
        ("entrada", "Operador Teste", "NF 123 do fornecedor"),
    ]
    assert items[0]["created_at"].endswith(("Z", "+00:00"))
    only_entries = client.get("/api/movements", headers=op_headers, params={"type": "entrada"}).json()
    assert only_entries["total"] == 1


def test_stock_position_and_csv_export(client, op_headers, catalog):
    entry(client, op_headers, catalog["rice"].id, catalog["cd"].id, 12.5, 2.25)
    position = client.get("/api/stock", headers=op_headers).json()
    rice = next(r for r in position["items"] if r["sku"] == "ARR-1")
    assert rice["by_location"] == {"CD": 12.5, "LOJA": 0}
    assert rice["stock_value"] == 28.13

    r = client.get("/api/stock/export.csv", headers=op_headers, params={"q": "arroz"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    text = r.content.decode("utf-8")
    assert text.startswith("\ufeff")
    header, row = text.lstrip("\ufeff").strip().split("\r\n")
    assert header.split(";")[:6] == ["SKU", "Produto", "Categoria", "Unidade", "Saldo CD", "Saldo LOJA"]
    assert row.split(";") == [
        "ARR-1",
        "Arroz 5 kg",
        "Mercearia",
        "UN",
        "12,5",
        "0",
        "12,5",
        "5",
        "2,25",
        "28,13",
        "Normal",
    ]
