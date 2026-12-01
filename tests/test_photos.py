"""Galerie web, filtres, miniatures, fichiers et suppression."""

from app.database import SessionLocal
from app.models import Photo

from .conftest import _auth, make_jpeg


def _upload_two(admin_client, make_device, upload):
    first = make_device("Alpha")
    second = make_device("Beta")
    photo_a = upload(
        first["token"], "plage.jpg", make_jpeg(color="orange", exif_date="2020:01:15 09:00:00")
    )["photo"]
    photo_b = upload(
        second["token"], "montagne.jpg", make_jpeg(color="purple", exif_date="2022:02:20 18:00:00")
    )["photo"]
    return first, second, photo_a, photo_b


def test_gallery_lists_and_filters(admin_client, make_device, upload):
    first, second, photo_a, photo_b = _upload_two(admin_client, make_device, upload)

    listing = admin_client.get("/api/photos")
    assert listing.status_code == 200
    data = listing.json()
    assert data["total"] == 2
    assert {item["filename"] for item in data["items"]} == {"plage.jpg", "montagne.jpg"}

    by_device = admin_client.get(f"/api/photos?device_id={first['id']}").json()
    assert by_device["total"] == 1
    assert by_device["items"][0]["id"] == photo_a["id"]

    search = admin_client.get("/api/photos?q=montagne").json()
    assert search["total"] == 1
    assert search["items"][0]["id"] == photo_b["id"]

    date_filter = admin_client.get("/api/photos?date_from=2021-01-01").json()
    assert date_filter["total"] == 1
    assert date_filter["items"][0]["id"] == photo_b["id"]

    date_range = admin_client.get(
        "/api/photos?date_from=2019-01-01&date_to=2021-12-31"
    ).json()
    assert date_range["total"] == 1
    assert date_range["items"][0]["id"] == photo_a["id"]

    invalid_media = admin_client.get("/api/photos?media=audio")
    assert invalid_media.status_code == 422


def test_gallery_media_filter(admin_client, make_device, upload):
    device = make_device()
    upload(device["token"], "photo.jpg", make_jpeg())
    upload(device["token"], "clip.mp4", b"contenu-video-factice", mime="video/mp4")

    images = admin_client.get("/api/photos?media=image").json()
    assert images["total"] == 1
    assert images["items"][0]["filename"] == "photo.jpg"

    videos = admin_client.get("/api/photos?media=video").json()
    assert videos["total"] == 1
    assert videos["items"][0]["is_video"] is True
    assert videos["items"][0]["thumb_url"] is None


def test_device_photos_are_scoped(admin_client, make_device, upload):
    first, second, photo_a, photo_b = _upload_two(admin_client, make_device, upload)

    mine = admin_client.get("/api/device/photos", headers=_auth(first["token"]))
    assert mine.status_code == 200
    assert mine.json()["total"] == 1
    assert mine.json()["items"][0]["id"] == photo_a["id"]

    search = admin_client.get(
        "/api/device/photos?q=plage", headers=_auth(first["token"])
    ).json()
    assert search["total"] == 1

    other = admin_client.get("/api/device/photos", headers=_auth(second["token"]))
    assert other.json()["items"][0]["id"] == photo_b["id"]

    stats = admin_client.get("/api/device/stats", headers=_auth(first["token"]))
    assert stats.status_code == 200
    assert stats.json()["photos"] == 1
    assert stats.json()["bytes"] > 0


def test_photo_access_control(admin_client, make_device, upload):
    first, second, photo_a, _photo_b = _upload_two(admin_client, make_device, upload)

    assert admin_client.get(f"/api/photos/{photo_a['id']}").status_code == 200
    assert admin_client.get(f"/api/photos/{photo_a['id']}/thumb").status_code == 200
    file_response = admin_client.get(f"/api/photos/{photo_a['id']}/file")
    assert file_response.status_code == 200
    assert file_response.headers["content-type"].startswith("image/jpeg")

    # Sans le cookie administrateur, l'accès est limité au propriétaire de la photo.
    admin_client.cookies.clear()
    own = admin_client.get(
        f"/api/photos/{photo_a['id']}/thumb", headers=_auth(first["token"])
    )
    assert own.status_code == 200

    foreign = admin_client.get(
        f"/api/photos/{photo_a['id']}/thumb", headers=_auth(second["token"])
    )
    assert foreign.status_code == 403

    anonymous = admin_client.get(f"/api/photos/{photo_a['id']}/thumb")
    assert anonymous.status_code == 401


def test_device_cannot_use_admin_gallery(admin_client, make_device):
    device = make_device()
    admin_client.cookies.clear()
    headers = _auth(device["token"])
    assert admin_client.get("/api/photos", headers=headers).status_code == 401
    assert admin_client.get("/api/dashboard", headers=headers).status_code == 401


def test_delete_photo_removes_file(admin_client, make_device, upload):
    device = make_device()
    photo = upload(device["token"], "a-supprimer.jpg", make_jpeg())["photo"]

    db = SessionLocal()
    try:
        stored = db.get(Photo, photo["id"]).stored_path
    finally:
        db.close()

    from pathlib import Path

    path = Path(stored)
    assert path.exists()
    deleted = admin_client.delete(f"/api/photos/{photo['id']}")
    assert deleted.status_code == 200
    assert not path.exists()
    assert admin_client.get(f"/api/photos/{photo['id']}").status_code == 404
    assert admin_client.delete(f"/api/photos/{photo['id']}").status_code == 404


def test_dashboard_and_photo_stats(admin_client, make_device, upload):
    device = make_device()
    upload(device["token"], "tableau.jpg", make_jpeg())

    dashboard = admin_client.get("/api/dashboard")
    assert dashboard.status_code == 200
    data = dashboard.json()
    assert data["counts"]["devices"] == 1
    assert data["counts"]["photos"] == 1
    assert len(data["recent_photos"]) == 1

    stats = admin_client.get("/api/photos/stats")
    assert stats.status_code == 200
    assert stats.json()["total"] == 1
    assert stats.json()["images"] == 1
