"""Sérialisation commune API."""

import datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from .models import Device, Photo
from .services.storage import quota_bytes_for

ONLINE_SECONDS = 300


def iso_utc(value: datetime.datetime | None) -> str | None:
    """Horodatage UTC stocké sans fuseau : on l'expose avec le suffixe « Z »."""
    if not value:
        return None
    return value.isoformat() + "Z"


def is_online(device: Device) -> bool:
    if device.revoked or not device.last_seen:
        return False
    return (datetime.datetime.utcnow() - device.last_seen).total_seconds() <= ONLINE_SECONDS


def device_stats(db: Session, device_ids: list[int] | None = None) -> dict[int, dict]:
    query = db.query(
        Photo.device_id,
        func.count(Photo.id),
        func.coalesce(func.sum(Photo.size), 0),
    ).group_by(Photo.device_id)
    if device_ids is not None:
        if not device_ids:
            return {}
        query = query.filter(Photo.device_id.in_(device_ids))
    return {
        device_id: {"photo_count": int(count), "bytes_used": int(total)}
        for device_id, count, total in query.all()
    }


def serialize_device(device: Device, stats: dict | None = None) -> dict:
    stats = stats or {"photo_count": 0, "bytes_used": 0}
    quota = quota_bytes_for(device)
    return {
        "id": device.id,
        "name": device.name,
        "folder": device.folder,
        "token_prefix": device.token_prefix,
        "platform": device.platform,
        "paired_at": iso_utc(device.paired_at),
        "last_seen": iso_utc(device.last_seen),
        "quota_gb": device.quota_gb,
        "quota_bytes": quota,
        "revoked": device.revoked,
        "online": is_online(device),
        "photo_count": stats.get("photo_count", 0),
        "bytes_used": stats.get("bytes_used", 0),
    }


def serialize_photo(photo: Photo, device_name: str | None = None) -> dict:
    return {
        "id": photo.id,
        "device_id": photo.device_id,
        "device_name": device_name or (photo.device.name if photo.device else None),
        "filename": photo.filename,
        "original_filename": photo.original_filename,
        "sha256": photo.sha256,
        "size": photo.size,
        "mime": photo.mime,
        "width": photo.width,
        "height": photo.height,
        # Prise de vue : heure locale de l'appareil (EXIF), sans fuseau.
        "taken_at": photo.taken_at.isoformat() if photo.taken_at else None,
        "uploaded_at": iso_utc(photo.uploaded_at),
        "thumb_url": f"/api/photos/{photo.id}/thumb" if photo.thumb_path else None,
        "file_url": f"/api/photos/{photo.id}/file",
        "is_video": bool(photo.mime and photo.mime.startswith("video/")),
    }