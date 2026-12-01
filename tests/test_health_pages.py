"""Santé du serveur, pages web et ressources de la PWA."""

import pytest

from .conftest import ADMIN


def test_health_endpoint(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["name"] == "CaudyClood Test"
    assert data["urls"]["local"].startswith("http://")


def test_login_page_and_redirects(client):
    page = client.get("/login")
    assert page.status_code == 200
    assert "CaudyClood" in page.text

    for path in ("/", "/gallery", "/settings"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/login"


def test_authenticated_pages_render(admin_client):
    for path in ("/", "/gallery", "/settings"):
        response = admin_client.get(path)
        assert response.status_code == 200, path
        assert "CaudyClood" in response.text


def test_pwa_assets_are_served(client):
    index = client.get("/pwa/")
    assert index.status_code == 200
    assert "CaudyClood" in index.text
    assert "./app.js" in index.text

    manifest = client.get("/pwa/manifest.json")
    assert manifest.status_code == 200
    data = manifest.json()
    assert data["short_name"] == "CaudyClood"
    assert data["start_url"] == "./"
    assert any(icon["sizes"] == "512x512" for icon in data["icons"])

    for asset in ("app.js", "sw.js", "styles.css", "jsqr.min.js"):
        response = client.get(f"/pwa/{asset}")
        assert response.status_code == 200, asset
        assert len(response.content) > 100

    for icon in ("icon-192.png", "icon-512.png", "maskable-512.png", "apple-touch-icon.png"):
        response = client.get(f"/pwa/icons/{icon}")
        assert response.status_code == 200, icon
        assert response.headers["content-type"].startswith("image/png")


def test_pwa_redirect(client):
    response = client.get("/pwa", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/pwa/"


def test_admin_icons_and_favicon(client):
    assert client.get("/favicon.ico").status_code == 200
    assert client.get("/static/icons/icon-192.png").status_code == 200


def test_openapi_and_docs(client):
    openapi = client.get("/api/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/api/uploads/init" in paths
    assert "/api/device/photos" in paths
