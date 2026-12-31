from app.config import get_settings
from tests.conftest import PASSWORD, login


def test_login_returns_token_pair_and_user(client, users):
    data = login(client, "admin")
    assert data["token_type"] == "bearer"
    assert data["user"]["role"] == "admin"
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.status_code == 200
    assert me.json()["username"] == "admin"


def test_wrong_password_and_missing_token_are_rejected(client, users):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "errada"})
    assert r.status_code == 401
    assert client.get("/api/products").status_code == 401
    assert client.get("/api/products", headers={"Authorization": "Bearer lixo"}).status_code == 401


def test_login_is_rate_limited_per_ip_and_user(client, users):
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "admin", "password": "x"}).status_code == 401
    blocked = client.post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
    assert blocked.status_code == 429
    # Outro usuário do mesmo IP não é afetado.
    assert client.post("/api/auth/login", json={"username": "operador", "password": PASSWORD}).status_code == 200


def test_refresh_issues_new_pair_and_tokens_are_not_interchangeable(client, users):
    data = login(client, "operador")
    r = client.post("/api/auth/refresh", json={"refresh_token": data["refresh_token"]})
    assert r.status_code == 200
    assert (
        client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).status_code == 200
    )
    # Token de renovação não serve como token de acesso, e vice-versa.
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {data['refresh_token']}"}).status_code == 401
    assert client.post("/api/auth/refresh", json={"refresh_token": data["access_token"]}).status_code == 401


def test_operator_cannot_manage_users(client, op_headers):
    assert client.get("/api/users", headers=op_headers).status_code == 403
    r = client.post(
        "/api/users",
        headers=op_headers,
        json={"username": "novo", "full_name": "Novo", "password": "senha-forte-1"},
    )
    assert r.status_code == 403


def test_admin_creates_and_updates_users(client, admin_headers):
    r = client.post(
        "/api/users",
        headers=admin_headers,
        json={"username": "Joana", "full_name": "Joana Teste", "role": "operador", "password": "senha-forte-1"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["username"] == "joana"
    dup = client.post(
        "/api/users",
        headers=admin_headers,
        json={"username": "joana", "full_name": "Outra", "password": "senha-forte-1"},
    )
    assert dup.status_code == 409
    weak = client.post(
        "/api/users", headers=admin_headers, json={"username": "fraca", "full_name": "Fraca", "password": "123"}
    )
    assert weak.status_code == 422

    joana_headers = {"Authorization": f"Bearer {login(client, 'joana', 'senha-forte-1')['access_token']}"}
    r = client.patch(f"/api/users/{r.json()['id']}", headers=admin_headers, json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    # Desativar derruba a sessão já aberta e impede novo login.
    assert client.get("/api/auth/me", headers=joana_headers).status_code == 401
    assert client.post("/api/auth/login", json={"username": "joana", "password": "senha-forte-1"}).status_code == 401


def test_admin_cannot_deactivate_or_demote_self(client, users, admin_headers):
    admin_id = users["admin"].id
    assert client.patch(f"/api/users/{admin_id}", headers=admin_headers, json={"is_active": False}).status_code == 409
    assert client.patch(f"/api/users/{admin_id}", headers=admin_headers, json={"role": "operador"}).status_code == 409


def test_password_change_revokes_existing_tokens(client, users, admin_headers):
    op = login(client, "operador")
    r = client.patch(f"/api/users/{users['operator'].id}", headers=admin_headers, json={"password": "outra-senha-123"})
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {op['access_token']}"}).status_code == 401
    assert client.post("/api/auth/refresh", json={"refresh_token": op["refresh_token"]}).status_code == 401
    assert login(client, "operador", "outra-senha-123")["user"]["username"] == "operador"


def test_demo_users_are_protected_in_demo_mode(client, users, admin_headers, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_mode", True)
    operator_id = users["operator"].id
    for change in ({"is_active": False}, {"role": "admin"}, {"password": "nova-senha-123"}):
        r = client.patch(f"/api/users/{operator_id}", headers=admin_headers, json=change)
        assert r.status_code == 409, change
    assert (
        client.patch(f"/api/users/{operator_id}", headers=admin_headers, json={"full_name": "Novo Nome"}).status_code
        == 200
    )
    info = client.get("/api/auth/demo").json()
    assert info["enabled"] is True
    assert {u["username"] for u in info["users"]} == {"admin", "operador"}


def test_demo_info_is_hidden_outside_demo_mode(client):
    assert client.get("/api/auth/demo").json() == {"enabled": False, "password": None, "users": []}


def test_cors_allows_only_configured_origins(client, users):
    allowed = client.options(
        "/api/auth/login",
        headers={"Origin": "https://felipebarboza1990.github.io", "Access-Control-Request-Method": "POST"},
    )
    assert allowed.headers.get("access-control-allow-origin") == "https://felipebarboza1990.github.io"
    denied = client.options(
        "/api/auth/login",
        headers={"Origin": "https://site-malicioso.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in denied.headers


def test_security_headers_and_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
