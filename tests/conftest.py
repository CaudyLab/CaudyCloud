"""Configuration partagée des tests CaudyClood."""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import tempfile

# Ces variables doivent être définies avant l'import de l'application :
# la configuration et le moteur SQLAlchemy sont créés à l'import.
os.environ["CAUDYCLOUD_TESTING"] = "1"
os.environ.pop("CAUDYCLOUD_ADMIN_PASSWORD", None)
_TEMP_DATA = tempfile.mkdtemp(prefix="caudyclood-tests-")
os.environ["CAUDYCLOUD_DATA"] = _TEMP_DATA

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.config import CONFIG, THUMBS_DIR, UPLOADS_DIR, update_config  # noqa: E402
from app.database import Base, engine, init_db  # noqa: E402
from app.main import create_app  # noqa: E402

ADMIN = {"username": "admin", "password": "admin"}


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def make_jpeg(color="navy", size=(16, 12), exif_date=None) -> bytes:
    image = Image.new("RGB", size, color=color)
    buffer = io.BytesIO()
    options = {}
    if exif_date:
        exif = Image.Exif()
        exif[36867] = exif_date  # DateTimeOriginal
        exif[306] = exif_date  # DateTime
        options["exif"] = exif.tobytes()
    image.save(buffer, format="JPEG", **options)
    return buffer.getvalue()


@pytest.fixture()
def client(tmp_path):
    Base.metadata.drop_all(bind=engine)
    init_db()
    for directory in (UPLOADS_DIR, THUMBS_DIR):
        shutil.rmtree(directory, ignore_errors=True)
        directory.mkdir(parents=True, exist_ok=True)
    update_config(
        {
            "server_name": "CaudyClood Test",
            "host": "127.0.0.1",
            "port": 8443,
            "root_dir": str(tmp_path / "photos"),
            "quota_per_device_gb": 0,
            "https_enabled": False,
            "tls_mode": "selfsigned",
            "upnp_enabled": False,
            "cloudflare_enabled": False,
            "first_run": False,
        }
    )
    application = create_app()
    with TestClient(application) as test_client:
        test_client.tmp_path = tmp_path
        yield test_client
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def admin_client(client):
    response = client.post("/api/auth/login", json=ADMIN)
    assert response.status_code == 200, response.text
    return client


@pytest.fixture()
def make_device(admin_client):
    def factory(name="Téléphone test", folder=None, platform="phone", quota_gb=None):
        payload = {"name": name, "platform": platform}
        if folder is not None:
            payload["folder"] = folder
        if quota_gb is not None:
            payload["quota_gb"] = quota_gb
        response = admin_client.post("/api/devices", json=payload)
        assert response.status_code == 201, response.text
        return response.json()

    return factory


@pytest.fixture()
def make_user(admin_client):
    def factory(username="alice", password="secret123", is_admin=False):
        response = admin_client.post(
            "/api/users",
            json={"username": username, "password": password, "is_admin": is_admin},
        )
        assert response.status_code == 201, response.text
        return response.json()

    return factory


@pytest.fixture()
def upload(client):
    def factory(token, filename, data, mime="image/jpeg"):
        headers = _auth(token)
        digest = hashlib.sha256(data).hexdigest()
        init = client.post(
            "/api/uploads/init",
            headers=headers,
            json={"filename": filename, "size": len(data), "sha256": digest, "mime": mime},
        )
        assert init.status_code == 200, init.text
        session = init.json()
        if session.get("duplicate"):
            return session
        upload_id = session["upload_id"]
        chunk_size = session.get("chunk_size") or 8 * 1024 * 1024
        offset = int(session.get("received") or 0)
        while offset < len(data):
            chunk = data[offset : offset + chunk_size]
            response = client.post(
                f"/api/uploads/{upload_id}/chunk?offset={offset}",
                headers={**headers, "Content-Type": "application/octet-stream"},
                content=chunk,
            )
            assert response.status_code == 200, response.text
            offset = response.json()["received"]
        completed = client.post(
            f"/api/uploads/{upload_id}/complete",
            headers=headers,
            json={"sha256": digest},
        )
        assert completed.status_code == 200, completed.text
        return completed.json()

    return factory


__all__ = ["ADMIN", "make_jpeg", "_auth"]
