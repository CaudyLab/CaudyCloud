"""Envois par morceaux, reprise, quotas et détection des doublons."""

import datetime
import hashlib

from app.database import SessionLocal
from app.models import Photo

from .conftest import _auth, make_jpeg


def _init(client, token, filename, data, mime="image/jpeg"):
    return client.post(
        "/api/uploads/init",
        headers=_auth(token),
        json={
            "filename": filename,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "mime": mime,
        },
    )


def test_upload_preserves_exif_and_creates_thumbnail(admin_client, make_device, upload, tmp_path):
    device = make_device("Pixel", folder="Pixel")
    data = make_jpeg(color="teal", size=(64, 48), exif_date="2021:07:14 10:30:00")
    result = upload(device["token"], "vacances.jpg", data)
    assert result["duplicate"] is False
    photo = result["photo"]
    assert photo["size"] == len(data)
    assert photo["mime"] == "image/jpeg"
    assert photo["taken_at"].startswith("2021-07-14T10:30:00")
    assert photo["thumb_url"]

    expected_dir = tmp_path / "photos" / "Pixel" / "2021" / "07"
    files = list(expected_dir.glob("*.jpg"))
    assert len(files) == 1
    stored = files[0]
    assert stored.read_bytes() == data

    db = SessionLocal()
    try:
        row = db.get(Photo, photo["id"])
        assert row is not None
        assert row.stored_path == str(stored)
        assert row.thumb_path and row.thumb_path.endswith(".jpg")
        assert (tmp_path / "photos").exists()
    finally:
        db.close()

    taken = datetime.datetime(2021, 7, 14, 10, 30, 0).timestamp()
    assert abs(stored.stat().st_mtime - taken) < 5


def test_duplicate_detection_is_per_device(admin_client, make_device, upload):
    first = make_device("Premier")
    second = make_device("Second")
    data = make_jpeg(color="red")

    initial = upload(first["token"], "identique.jpg", data)
    again = upload(first["token"], "identique.jpg", data)
    assert again["duplicate"] is True
    assert again["photo"]["id"] == initial["photo"]["id"]
    assert "déjà" in again["message"].lower()

    other_device = upload(second["token"], "identique.jpg", data)
    assert other_device["duplicate"] is False
    assert other_device["photo"]["id"] != initial["photo"]["id"]

    digest = hashlib.sha256(data).hexdigest()
    check = admin_client.get(
        f"/api/device/photos/check?sha256={digest}", headers=_auth(first["token"])
    )
    assert check.status_code == 200
    assert check.json()["exists"] is True
    assert check.json()["photo"]["id"] == initial["photo"]["id"]

    other_check = admin_client.get(
        f"/api/device/photos/check?sha256={digest}", headers=_auth(second["token"])
    )
    assert other_check.json()["exists"] is True


def test_resume_and_wrong_offset(admin_client, make_device):
    device = make_device()
    data = make_jpeg(color="blue", size=(200, 200))
    init = _init(admin_client, device["token"], "reprise.jpg", data)
    assert init.status_code == 200
    upload_id = init.json()["upload_id"]
    assert upload_id

    half = len(data) // 2
    first = admin_client.post(
        f"/api/uploads/{upload_id}/chunk?offset=0",
        headers=_auth(device["token"]),
        content=data[:half],
    )
    assert first.status_code == 200
    assert first.json()["received"] == half

    wrong = admin_client.post(
        f"/api/uploads/{upload_id}/chunk?offset=0",
        headers=_auth(device["token"]),
        content=data[:half],
    )
    assert wrong.status_code == 409
    assert wrong.json()["detail"]["received"] == half

    pending = admin_client.get("/api/uploads/pending", headers=_auth(device["token"]))
    assert pending.status_code == 200
    assert any(item["upload_id"] == upload_id for item in pending.json())

    second = admin_client.post(
        f"/api/uploads/{upload_id}/chunk?offset={half}",
        headers=_auth(device["token"]),
        content=data[half:],
    )
    assert second.status_code == 200
    assert second.json()["received"] == len(data)

    complete = admin_client.post(
        f"/api/uploads/{upload_id}/complete",
        headers=_auth(device["token"]),
        json={"sha256": hashlib.sha256(data).hexdigest()},
    )
    assert complete.status_code == 200
    assert complete.json()["duplicate"] is False

    pending_after = admin_client.get("/api/uploads/pending", headers=_auth(device["token"]))
    assert pending_after.json() == []


def test_cancel_upload(admin_client, make_device):
    device = make_device()
    data = make_jpeg()
    init = _init(admin_client, device["token"], "annule.jpg", data)
    upload_id = init.json()["upload_id"]
    cancelled = admin_client.delete(
        f"/api/uploads/{upload_id}", headers=_auth(device["token"])
    )
    assert cancelled.status_code == 200
    assert admin_client.get(
        f"/api/uploads/{upload_id}", headers=_auth(device["token"])
    ).status_code == 404


def test_quota_is_enforced(admin_client, make_device):
    device = make_device(quota_gb=0.0000001)  # environ 107 octets
    data = make_jpeg(color="green", size=(128, 128))
    response = _init(admin_client, device["token"], "trop-gros.jpg", data)
    assert response.status_code == 413
    assert "Quota" in response.json()["detail"]


def test_invalid_upload_payloads(admin_client, make_device):
    device = make_device()
    token = device["token"]
    zero = admin_client.post(
        "/api/uploads/init",
        headers=_auth(token),
        json={"filename": "vide.jpg", "size": 0, "mime": "image/jpeg"},
    )
    assert zero.status_code == 422

    bad_hash = admin_client.post(
        "/api/uploads/init",
        headers=_auth(token),
        json={"filename": "photo.jpg", "size": 10, "sha256": "abc"},
    )
    assert bad_hash.status_code == 422


def test_chunk_size_is_negotiated_and_bounded(admin_client, make_device):
    device = make_device()
    data = make_jpeg()
    response = admin_client.post(
        "/api/uploads/init",
        headers=_auth(device["token"]),
        json={"filename": "petit.jpg", "size": len(data), "chunk_size": 256 * 1024},
    )
    assert response.status_code == 200
    assert response.json()["chunk_size"] == 256 * 1024

    too_big = admin_client.post(
        "/api/uploads/init",
        headers=_auth(device["token"]),
        json={"filename": "gros.jpg", "size": len(data), "chunk_size": 64 * 1024 * 1024},
    )
    assert too_big.status_code == 422

    too_small = admin_client.post(
        "/api/uploads/init",
        headers=_auth(device["token"]),
        json={"filename": "minuscule.jpg", "size": len(data), "chunk_size": 1024},
    )
    assert too_small.status_code == 422


def test_upload_without_client_hash_still_detects_duplicate(admin_client, make_device):
    """Les grosses vidéos ne sont pas hachées sur le téléphone."""
    device = make_device()
    headers = _auth(device["token"])
    data = make_jpeg()

    def send(filename):
        init = admin_client.post(
            "/api/uploads/init",
            headers=headers,
            json={"filename": filename, "size": len(data), "mime": "video/mp4"},
        )
        assert init.status_code == 200, init.text
        session = init.json()
        assert session["duplicate"] is False
        upload_id = session["upload_id"]
        chunk = admin_client.post(
            f"/api/uploads/{upload_id}/chunk?offset=0",
            headers={**headers, "Content-Type": "application/octet-stream"},
            content=data,
        )
        assert chunk.status_code == 200, chunk.text
        complete = admin_client.post(
            f"/api/uploads/{upload_id}/complete", headers=headers, json={}
        )
        assert complete.status_code == 200, complete.text
        return complete.json()

    first = send("video.mp4")
    second = send("copie.mp4")
    assert first["duplicate"] is False
    assert first["photo"]["sha256"]
    assert second["duplicate"] is True
    assert second["photo"]["id"] == first["photo"]["id"]


def test_chunk_cannot_exceed_announced_size(admin_client, make_device):
    device = make_device()
    data = make_jpeg()
    init = _init(admin_client, device["token"], "depasse.jpg", data)
    upload_id = init.json()["upload_id"]
    response = admin_client.post(
        f"/api/uploads/{upload_id}/chunk?offset=0",
        headers=_auth(device["token"]),
        content=data + b"trop",
    )
    assert response.status_code == 400
