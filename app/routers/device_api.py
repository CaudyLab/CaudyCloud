"""API destinée aux appareils appairés (PWA et client PC)."""

import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..auth import get_current_device
from ..config import CONFIG
from ..database import get_db
from ..models import Device, Photo
from ..serializers import iso_utc, serialize_device, serialize_photo
from ..services.network import api_base_urls, server_urls
from ..services.storage import quota_bytes_for

router = APIRouter(prefix="/api/device", tags=["device"])


@router.get("/ping")
def ping(device: Device = Depends(get_current_device)):
    return {
        "ok": True,
        "server_time": datetime.datetime.utcnow().isoformat() + "Z",
        "device": device.name,
    }


@router.get("/me")
def me(device: Device = Depends(get_current_device), db: Session = Depends(get_db)):
    quota = quota_bytes_for(device)
    used = sum(row[0] or 0 for row in db.query(Photo.size).filter(Photo.device_id == device.id).all())
    data = serialize_device(device, {"photo_count": db.query(Photo).filter(Photo.device_id == device.id).count(), "bytes_used": used})
    data.update({
        "server": {
            "name": CONFIG.get("server_name", "CaudyClood"),
            "version": CONFIG.get("version", "1.0.0"),
            "https": bool(CONFIG.get("https_enabled", True)),
            "urls": server_urls(),
            # La PWA mémorise ces adresses et bascule automatiquement sur le
            # tunnel Cloudflare lorsque l'adresse locale n'est plus joignable.
            "endpoints": api_base_urls(),
            "pwa_url": "/pwa/",
        },
        "quota_bytes": quota,
        "quota_used": used,
        "quota_remaining": (quota - used) if quota is not None else None,
    })
    return data


@router.get("/photos")
def my_photos(
    q: str | None = Query(None, max_length=200),
    date_from: datetime.date | None = Query(None),
    date_to: datetime.date | None = Query(None),
    media: str | None = Query(None, pattern="^(image|video)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
):
    query = db.query(Photo).filter(Photo.device_id == device.id)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(
            (Photo.filename.ilike(pattern)) | (Photo.original_filename.ilike(pattern))
        )
    if date_from:
        query = query.filter(Photo.taken_at >= datetime.datetime.combine(date_from, datetime.time.min))
    if date_to:
        query = query.filter(Photo.taken_at <= datetime.datetime.combine(date_to, datetime.time.max))
    if media == "image":
        query = query.filter(Photo.mime.like("image/%"))
    elif media == "video":
        query = query.filter(Photo.mime.like("video/%"))
    total = query.count()
    items = (
        query.order_by(Photo.taken_at.desc(), Photo.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [serialize_photo(photo) for photo in items],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size if total else 0,
    }


@router.get("/photos/check")
def check_photo(
    sha256: str = Query(..., min_length=64, max_length=64),
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
):
    value = sha256.strip().lower()
    if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise HTTPException(status_code=400, detail="Hash SHA-256 invalide.")
    photo = (
        db.query(Photo)
        .filter(Photo.device_id == device.id, Photo.sha256 == value)
        .first()
    )
    return {
        "exists": bool(photo),
        "photo": serialize_photo(photo) if photo else None,
    }


@router.get("/stats")
def stats(device: Device = Depends(get_current_device), db: Session = Depends(get_db)):
    query = db.query(Photo).filter(Photo.device_id == device.id)
    total = query.count()
    total_bytes = sum(row[0] or 0 for row in query.with_entities(Photo.size).all())
    last = query.order_by(Photo.uploaded_at.desc()).first()
    quota = quota_bytes_for(device)
    return {
        "device": device.name,
        "photos": total,
        "bytes": total_bytes,
        "quota_bytes": quota,
        "quota_remaining": (quota - total_bytes) if quota is not None else None,
        "last_upload": iso_utc(last.uploaded_at) if last else None,
    }