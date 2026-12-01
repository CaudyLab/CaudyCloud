"""Gestion des appareils, appairage et jetons."""

from .conftest import _auth, make_jpeg


def test_create_device_returns_pairing_data(admin_client, make_device):
    device = make_device("Téléphone d'Alice", platform="phone", quota_gb=2)
    assert device["name"] == "Téléphone d'Alice"
    assert device["folder"] == "Téléphone_d'Alice"
    assert len(device["token"]) >= 32
    assert device["token_prefix"] == device["token"][:8]
    assert device["pairing_url"].startswith("http")
    assert "#pair=" in device["pairing_url"]
    assert device["qr_data_url"].startswith("data:image/png;base64,")
    assert device["quota_gb"] == 2

    listing = admin_client.get("/api/devices")
    assert listing.status_code == 200
    names = [entry["name"] for entry in listing.json()]
    assert "Téléphone d'Alice" in names


def test_device_token_authenticates_device_api(admin_client, make_device):
    device = make_device()
    token = device["token"]
    ping = admin_client.get("/api/device/ping", headers=_auth(token))
    assert ping.status_code == 200
    assert ping.json()["device"] == device["name"]

    me = admin_client.get("/api/device/me", headers=_auth(token))
    assert me.status_code == 200
    assert me.json()["id"] == device["id"]
    server = me.json()["server"]
    assert server["name"] == "CaudyClood Test"
    # La PWA apprend ces adresses pour basculer toute seule du Wi-Fi au
    # réseau mobile (tunnel Cloudflare / WAN).
    endpoints = server.get("endpoints")
    assert isinstance(endpoints, list) and endpoints
    assert all(url.startswith(("http://", "https://")) for url in endpoints)
    assert server["urls"]["endpoints"] == endpoints

    bad = admin_client.get("/api/device/ping", headers=_auth("jeton-invalide"))
    assert bad.status_code == 401


def test_device_names_and_folders_are_unique(admin_client, make_device):
    make_device("Tablette", folder="Tablette")
    duplicate_name = admin_client.post(
        "/api/devices", json={"name": "Tablette", "platform": "tablet"}
    )
    assert duplicate_name.status_code == 409

    duplicate_folder = admin_client.post(
        "/api/devices", json={"name": "Autre", "folder": "Tablette", "platform": "tablet"}
    )
    assert duplicate_folder.status_code == 409

    auto_folder = make_device("Autre")
    assert auto_folder["folder"] == "Autre"


def test_update_device_rename_folder_and_quota(admin_client, make_device, upload):
    device = make_device("Ancien nom", folder="Ancien_dossier", quota_gb=5)
    updated = admin_client.patch(
        f"/api/devices/{device['id']}",
        json={"name": "Nouveau nom", "folder": "Nouveau_dossier", "quota_gb": 1.5},
    )
    assert updated.status_code == 200
    data = updated.json()
    assert data["name"] == "Nouveau nom"
    assert data["folder"] == "Nouveau_dossier"
    assert data["quota_gb"] == 1.5

    cleared = admin_client.patch(f"/api/devices/{device['id']}", json={"quota_gb": None})
    assert cleared.status_code == 200
    assert cleared.json()["quota_gb"] is None

    not_found = admin_client.patch("/api/devices/9999", json={"name": "X"})
    assert not_found.status_code == 404


def test_reset_token_and_revoke(admin_client, make_device):
    device = make_device()
    old_token = device["token"]

    reset = admin_client.post(f"/api/devices/{device['id']}/reset-token")
    assert reset.status_code == 200
    new_token = reset.json()["token"]
    assert new_token != old_token
    assert reset.json()["pairing_url"].endswith("#pair=" + new_token)

    assert admin_client.get("/api/device/ping", headers=_auth(old_token)).status_code == 401
    assert admin_client.get("/api/device/ping", headers=_auth(new_token)).status_code == 200

    revoked = admin_client.post(f"/api/devices/{device['id']}/revoke")
    assert revoked.status_code == 200
    assert admin_client.get("/api/device/ping", headers=_auth(new_token)).status_code == 401


def test_delete_device_removes_photos(admin_client, make_device, upload, tmp_path):
    device = make_device("À supprimer")
    result = upload(device["token"], "photo.jpg", make_jpeg())
    assert result["photo"]["id"]

    deleted = admin_client.delete(f"/api/devices/{device['id']}")
    assert deleted.status_code == 200
    assert admin_client.get(f"/api/devices/{device['id']}").status_code == 404

    folder = tmp_path / "photos" / device["folder"]
    assert not folder.exists()
