from tests.conftest import entry


def create_order(client, headers, catalog, items=None):
    items = items or [
        {"product_id": catalog["rice"].id, "quantity": 10, "unit_cost": 8},
        {"product_id": catalog["beans"].id, "quantity": 20, "unit_cost": 6.5},
    ]
    r = client.post(
        "/api/purchase-orders",
        headers=headers,
        json={"supplier_id": catalog["s1"].id, "location_id": catalog["cd"].id, "items": items},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_full_flow_with_partial_receipt(client, op_headers, catalog):
    rice = catalog["rice"].id
    entry(client, op_headers, rice, catalog["cd"].id, 10, 5)  # saldo 10 a R$ 5
    order = create_order(client, op_headers, catalog)
    assert order["status"] == "draft"
    assert order["number"] == f"PC-{order['id']:05d}"
    assert order["total"] == 210.0

    sent = client.post(f"/api/purchase-orders/{order['id']}/send", headers=op_headers).json()
    assert sent["status"] == "sent" and sent["sent_at"]
    detail = client.get(f"/api/products/{rice}", headers=op_headers).json()
    assert detail["on_order"] == 10

    items = {i["product_id"]: i["id"] for i in order["items"]}
    partial = client.post(
        f"/api/purchase-orders/{order['id']}/receive",
        headers=op_headers,
        json={"items": [{"item_id": items[rice], "quantity": 4}], "note": "NF 555"},
    )
    assert partial.status_code == 200, partial.text
    assert partial.json()["status"] == "partially_received"

    detail = client.get(f"/api/products/{rice}", headers=op_headers).json()
    assert detail["on_hand"] == 14
    assert detail["on_order"] == 6
    assert detail["avg_cost"] == round((10 * 5 + 4 * 8) / 14, 4)

    movement = client.get("/api/movements", headers=op_headers, params={"type": "entrada", "product_id": rice})
    latest = movement.json()["items"][0]
    assert latest["purchase_order_id"] == order["id"]
    assert latest["reference"] == order["number"]
    assert "NF 555" in latest["reason"]

    rest = client.post(
        f"/api/purchase-orders/{order['id']}/receive",
        headers=op_headers,
        json={
            "items": [
                {"item_id": items[rice], "quantity": 6},
                {"item_id": items[catalog["beans"].id], "quantity": 20},
            ]
        },
    )
    body = rest.json()
    assert body["status"] == "received" and body["received_at"]
    assert all(i["quantity_received"] == i["quantity"] for i in body["items"])
    assert client.get(f"/api/products/{rice}", headers=op_headers).json()["on_order"] == 0


def test_invalid_transitions(client, op_headers, catalog):
    order = create_order(client, op_headers, catalog)
    oid, item = order["id"], order["items"][0]["id"]
    receive = {"items": [{"item_id": item, "quantity": 1}]}
    assert client.post(f"/api/purchase-orders/{oid}/receive", headers=op_headers, json=receive).status_code == 409
    assert client.post(f"/api/purchase-orders/{oid}/send", headers=op_headers).status_code == 200
    assert client.post(f"/api/purchase-orders/{oid}/send", headers=op_headers).status_code == 409
    edit = client.put(f"/api/purchase-orders/{oid}", headers=op_headers, json={"notes": "tarde demais"})
    assert edit.status_code == 409
    over = {"items": [{"item_id": item, "quantity": 11}]}
    assert client.post(f"/api/purchase-orders/{oid}/receive", headers=op_headers, json=over).status_code == 422
    foreign = {"items": [{"item_id": 9999, "quantity": 1}]}
    assert client.post(f"/api/purchase-orders/{oid}/receive", headers=op_headers, json=foreign).status_code == 422
    assert client.post(f"/api/purchase-orders/{oid}/receive", headers=op_headers, json=receive).status_code == 200
    # Com recebimento parcial, cancelar deixaria entradas sem pedido válido.
    assert client.post(f"/api/purchase-orders/{oid}/cancel", headers=op_headers).status_code == 409


def test_failed_receipt_changes_nothing(client, op_headers, catalog):
    order = create_order(client, op_headers, catalog)
    client.post(f"/api/purchase-orders/{order['id']}/send", headers=op_headers)
    first, second = order["items"]
    r = client.post(
        f"/api/purchase-orders/{order['id']}/receive",
        headers=op_headers,
        json={"items": [{"item_id": first["id"], "quantity": 5}, {"item_id": second["id"], "quantity": 99}]},
    )
    assert r.status_code == 422
    again = client.get(f"/api/purchase-orders/{order['id']}", headers=op_headers).json()
    assert again["status"] == "sent"
    assert [i["quantity_received"] for i in again["items"]] == [0, 0]
    assert client.get("/api/movements", headers=op_headers).json()["total"] == 0


def test_draft_can_be_edited_and_cancelled(client, op_headers, catalog):
    order = create_order(client, op_headers, catalog)
    r = client.put(
        f"/api/purchase-orders/{order['id']}",
        headers=op_headers,
        json={
            "notes": "Negociado 5% off",
            "items": [{"product_id": catalog["rice"].id, "quantity": 3, "unit_cost": 7.6}],
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["notes"] == "Negociado 5% off"
    assert [(i["product_sku"], i["quantity"]) for i in r.json()["items"]] == [("ARR-1", 3)]
    cancelled = client.post(
        f"/api/purchase-orders/{order['id']}/cancel", headers=op_headers, json={"reason": "Fornecedor sem estoque"}
    )
    assert cancelled.json()["status"] == "cancelled"
    listed = client.get("/api/purchase-orders", headers=op_headers, params={"status": ["draft", "sent"]}).json()
    assert listed["total"] == 0


def test_order_validation(client, op_headers, catalog):
    rice = catalog["rice"].id
    dup = [{"product_id": rice, "quantity": 1, "unit_cost": 1}, {"product_id": rice, "quantity": 2, "unit_cost": 1}]
    base = {"supplier_id": catalog["s1"].id, "location_id": catalog["cd"].id}
    assert client.post("/api/purchase-orders", headers=op_headers, json={**base, "items": dup}).status_code == 422
    assert client.post("/api/purchase-orders", headers=op_headers, json={**base, "items": []}).status_code == 422
    missing = {**base, "supplier_id": 999, "items": dup[:1]}
    assert client.post("/api/purchase-orders", headers=op_headers, json=missing).status_code == 404
