"""Authentification web et gestion des utilisateurs."""

from .conftest import ADMIN


def test_login_rejects_bad_credentials(client):
    response = client.post("/api/auth/login", json={"username": "admin", "password": "mauvais"})
    assert response.status_code == 401
    assert "incorrect" in response.json()["detail"]


def test_login_me_logout(client):
    response = client.post("/api/auth/login", json=ADMIN)
    assert response.status_code == 200
    assert response.json()["username"] == "admin"
    assert "caudyclood_token" in response.cookies

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["is_admin"] is True

    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_change_password(admin_client):
    wrong = admin_client.post(
        "/api/auth/change-password",
        json={"current_password": "mauvais", "new_password": "nouveau123"},
    )
    assert wrong.status_code == 400

    changed = admin_client.post(
        "/api/auth/change-password",
        json={"current_password": "admin", "new_password": "nouveau123"},
    )
    assert changed.status_code == 200

    admin_client.post("/api/auth/logout")
    assert admin_client.post("/api/auth/login", json=ADMIN).status_code == 401
    assert admin_client.post(
        "/api/auth/login", json={"username": "admin", "password": "nouveau123"}
    ).status_code == 200


def test_user_management(admin_client, make_user):
    user = make_user("alice", "secret123", False)
    assert user["is_admin"] is False

    duplicate = admin_client.post(
        "/api/users", json={"username": "alice", "password": "secret123"}
    )
    assert duplicate.status_code == 409

    invalid = admin_client.post(
        "/api/users", json={"username": "a b", "password": "secret123"}
    )
    assert invalid.status_code == 400

    listing = admin_client.get("/api/users")
    assert listing.status_code == 200
    assert {entry["username"] for entry in listing.json()} == {"admin", "alice"}

    alice_client = admin_client
    alice_client.post("/api/auth/logout")
    login = alice_client.post("/api/auth/login", json={"username": "alice", "password": "secret123"})
    assert login.status_code == 200
    assert alice_client.get("/api/users").status_code == 403
    assert alice_client.get("/api/devices").status_code == 403
    assert alice_client.get("/settings", follow_redirects=False).status_code == 303


def test_last_admin_protection(admin_client, make_user):
    admin_id = admin_client.get("/api/auth/me").json()["id"]
    demote = admin_client.patch(f"/api/users/{admin_id}", json={"is_admin": False})
    assert demote.status_code == 400

    delete_self = admin_client.delete(f"/api/users/{admin_id}")
    assert delete_self.status_code == 400

    other = make_user("bob", "secret123", True)
    deleted = admin_client.delete(f"/api/users/{other['id']}")
    assert deleted.status_code == 200
    assert admin_client.delete(f"/api/users/{other['id']}").status_code == 404
