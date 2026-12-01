"""Paramètres, état système, journal et actions de maintenance."""

from pathlib import Path

from .conftest import _auth, make_jpeg


def test_settings_require_admin(client):
    assert client.get("/api/settings").status_code == 401
    assert client.get("/api/system/status").status_code == 401
    assert client.get("/api/events").status_code == 401


def test_get_and_patch_settings(admin_client):
    settings = admin_client.get("/api/settings")
    assert settings.status_code == 200
    data = settings.json()
    assert data["server_name"] == "CaudyClood Test"
    assert "cloudflare_token" not in data
    assert data["cloudflare_token_set"] is False

    patched = admin_client.patch(
        "/api/settings",
        json={"server_name": "Mon nuage", "quota_per_device_gb": 12.5, "auto_open_browser": True},
    )
    assert patched.status_code == 200
    payload = patched.json()
    assert payload["settings"]["server_name"] == "Mon nuage"
    assert payload["settings"]["quota_per_device_gb"] == 12.5
    assert payload["restart_required"] is False
    assert "enregistrés" in payload["message"].lower()

    assert admin_client.get("/api/settings").json()["server_name"] == "Mon nuage"


def test_settings_validation(admin_client, tmp_path):
    file_path = tmp_path / "fichier.txt"
    file_path.write_text("pas un dossier", encoding="utf-8")
    invalid_root = admin_client.patch("/api/settings", json={"root_dir": str(file_path)})
    assert invalid_root.status_code == 400

    invalid_tls = admin_client.patch("/api/settings", json={"tls_mode": "bidon"})
    assert invalid_tls.status_code == 400

    custom_without_files = admin_client.patch("/api/settings", json={"tls_mode": "custom"})
    assert custom_without_files.status_code == 400

    valid_root = admin_client.patch(
        "/api/settings", json={"root_dir": str(tmp_path / "nouveau-dossier")}
    )
    assert valid_root.status_code == 200
    assert Path(valid_root.json()["settings"]["root_dir"]).is_dir()


def test_settings_restart_requires_controller(admin_client):
    response = admin_client.post("/api/settings/restart")
    assert response.status_code == 503
    assert "run.bat" in response.json()["detail"]


def test_system_status_and_qr(admin_client):
    status = admin_client.get("/api/system/status")
    assert status.status_code == 200
    data = status.json()
    assert data["server"]["name"] == "CaudyClood Test"
    assert "python" in data
    assert "disk" in data
    assert "certificate" in data
    assert data["firewall_help"]

    qr = admin_client.get("/api/system/qr?url=https%3A%2F%2F192.168.1.10%3A8443%2Fpwa%2F")
    assert qr.status_code == 200
    assert qr.json()["qr_data_url"].startswith("data:image/png;base64,")

    invalid_qr = admin_client.get("/api/system/qr?url=pas-une-url")
    assert invalid_qr.status_code == 400


def test_events_are_logged(admin_client, make_device):
    make_device("Journalisé")
    events = admin_client.get("/api/events?category=devices")
    assert events.status_code == 200
    messages = [event["message"] for event in events.json()]
    assert any("Journalisé" in message for message in messages)

    filtered = admin_client.get("/api/events?level=warning")
    assert filtered.status_code == 200


def test_photo_stats_and_devices_endpoints(admin_client, make_device, upload):
    device = make_device()
    upload(device["token"], "stats.jpg", make_jpeg())

    devices = admin_client.get("/api/photos/devices")
    assert devices.status_code == 200
    assert devices.json()[0]["name"] == device["name"]

    stats = admin_client.get("/api/photos/stats")
    assert stats.json()["total"] == 1


def test_non_admin_cannot_change_settings(admin_client, make_user):
    make_user("charlie", "secret123", False)
    admin_client.post("/api/auth/logout")
    assert admin_client.post(
        "/api/auth/login", json={"username": "charlie", "password": "secret123"}
    ).status_code == 200

    assert admin_client.get("/api/settings").status_code == 403
    assert admin_client.patch("/api/settings", json={"server_name": "X"}).status_code == 403
    assert admin_client.get("/api/system/status").status_code == 403
    assert admin_client.get("/api/dashboard").status_code == 403
    assert admin_client.get("/api/events").status_code == 403
    assert admin_client.get("/api/photos").status_code == 403


def test_device_token_cannot_reach_admin_api(admin_client, make_device):
    device = make_device()
    admin_client.cookies.clear()
    headers = _auth(device["token"])
    for path in (
        "/api/settings",
        "/api/system/status",
        "/api/devices",
        "/api/dashboard",
        "/api/photos",
        "/api/events",
    ):
        response = admin_client.get(path, headers=headers)
        assert response.status_code == 401, path
