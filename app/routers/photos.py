"""Galerie photo : liste, filtres, fichiers, miniatures, suppression."""

import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..auth import any_principal, get_current_user, require_admin
from ..database import get_db
from ..models import Device, Photo, User
from ..serializers import serialize_photo
from ..services.events import log_event
from ..services.storage import delete_photo_files, make_thumbnail

router = APIRouter(prefix="/api/photos", tags=["photos"])


def _filtered_query(
    db: Session,
    device_id: int | None,
    q: str | None,
    date_from: datetime.date | None,
    date_to: datetime.date | None,
    media: str | None = None,
):
    query = db.query(Photo)
    if device_id:
        query = query.filter(Photo.device_id == device_id)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(
            (Photo.filename.ilike(pattern))
            | (Photo.original_filename.ilike(pattern))
            | (Photo.sha256.ilike(pattern))
        )
    if date_from:
        query = query.filter(Photo.taken_at >= datetime.datetime.combine(date_from, datetime.time.min))
    if date_to:
        query = query.filter(Photo.taken_at <= datetime.datetime.combine(date_to, datetime.time.max))
    if media == "image":
        query = query.filter(Photo.mime.like("image/%"))
    elif media == "video":
        query = query.filter(Photo.mime.like("video/%"))
    return query


@router.get("/devices")
def photo_devices(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    devices = db.query(Device).order_by(Device.name).all()
    return [{"id": device.id, "name": device.name, "revoked": device.revoked} for device in devices]


@router.get("/stats")
def photo_stats(
    _user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    total = db.query(Photo).count()
    total_bytes = sum(row[0] or 0 for row in db.query(Photo.size).all())
    videos = db.query(Photo).filter(Photo.mime.like("video/%")).count()
    return {
        "total": total,
        "images": total - videos,
        "videos": videos,
        "bytes": total_bytes,
    }


@router.get("")
def list_photos(
    device_id: int | None = Query(None),
    q: str | None = Query(None, max_length=200),
    date_from: datetime.date | None = Query(None),
    date_to: datetime.date | None = Query(None),
    media: str | None = Query(None, pattern="^(image|video)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(48, ge=1, le=200),
    _user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    query = _filtered_query(db, device_id, q, date_from, date_to, media)
    total = query.count()
    items = (
        query.order_by(Photo.taken_at.desc(), Photo.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    pages = (total + page_size - 1) // page_size if total else 0
    return {
        "items": [serialize_photo(photo) for photo in items],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }


def _get_photo_authorized(request: Request, photo_id: int, db: Session) -> Photo:
    kind, principal = any_principal(request, db)
    if kind is None:
        raise HTTPException(status_code=401, detail="Authentification requise.")
    photo = db.get(Photo, photo_id)
    if not photo:
        raise HTTPException(status_code=404, detail="Photo introuvable.")
    if kind == "device" and photo.device_id != principal.id:
        raise HTTPException(status_code=403, detail="Cette photo appartient à un autre appareil.")
    return photo


@router.get("/{photo_id}")
def get_photo(
    photo_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    photo = _get_photo_authorized(request, photo_id, db)
    return serialize_photo(photo)


@router.get("/{photo_id}/thumb")
def get_thumbnail(
    photo_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    photo = _get_photo_authorized(request, photo_id, db)
    thumb = Path(photo.thumb_path) if photo.thumb_path else None
    if not thumb or not thumb.exists():
        if photo.mime and photo.mime.startswith("image/"):
            generated = make_thumbnail(Path(photo.stored_path), photo.sha256)
            if generated:
                photo.thumb_path = generated
                db.commit()
                thumb = Path(generated)
    if not thumb or not thumb.exists():
        raise HTTPException(status_code=404, detail="Miniature indisponible.")
    return FileResponse(thumb, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/{photo_id}/file")
def get_file(
    photo_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    photo = _get_photo_authorized(request, photo_id, db)
    path = Path(photo.stored_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Fichier introuvable sur le disque.")
    return FileResponse(
        path,
        media_type=photo.mime or "application/octet-stream",
        filename=photo.original_filename or photo.filename,
    )


@router.delete("/{photo_id}")
def delete_photo(
    photo_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    photo = db.get(Photo, photo_id)
    if not photo:
        raise HTTPException(status_code=404, detail="Photo introuvable.")
    name = photo.filename
    device_id = photo.device_id
    delete_photo_files(photo)
    db.delete(photo)
    db.commit()
    log_event(db, f"Photo « {name} » supprimée par {admin.username}", category="photos", device_id=device_id)
    return {"ok": True}