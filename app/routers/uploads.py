"""Envoi par morceaux, reprise et détection des doublons."""

import datetime
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from ..auth import get_current_device
from ..config import UPLOADS_DIR
from ..database import get_db
from ..models import Device, Photo, Upload
from ..schemas import CompleteIn, UploadInitIn
from ..serializers import iso_utc, serialize_photo
from ..services.events import log_event
from ..services.storage import (
    CHUNK_SIZE,
    StorageError,
    cleanup_upload_file,
    enforce_quota,
    finalize_upload,
    sanitize_filename,
)

router = APIRouter(prefix="/api/uploads", tags=["uploads"])


def _owned_upload(db: Session, upload_id: str, device: Device) -> Upload:
    upload = db.query(Upload).filter(Upload.id == upload_id, Upload.device_id == device.id).first()
    if not upload:
        raise HTTPException(status_code=404, detail="Envoi introuvable ou expiré.")
    return upload


@router.post("/init")
def init_upload(
    payload: UploadInitIn,
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
):
    sha = (payload.sha256 or "").lower() or None
    if sha:
        existing = (
            db.query(Photo)
            .filter(Photo.device_id == device.id, Photo.sha256 == sha)
            .first()
        )
        if existing:
            return {
                "upload_id": None,
                "chunk_size": CHUNK_SIZE,
                "received": existing.size,
                "duplicate": True,
                "photo": serialize_photo(existing),
                "message": "Doublon ignoré : cette photo est déjà sur le serveur.",
            }
    try:
        enforce_quota(db, device, payload.size)
    except StorageError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # Le client peut demander des morceaux plus petits (vidéo, réseau mobile
    # ou tunnel) : on borne la valeur pour garder une reprise efficace.
    requested = payload.chunk_size or CHUNK_SIZE
    chunk_size = min(max(int(requested), 128 * 1024), CHUNK_SIZE)

    upload_id = uuid.uuid4().hex
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    part_path = UPLOADS_DIR / f"{upload_id}.part"
    part_path.touch()
    upload = Upload(
        id=upload_id,
        device_id=device.id,
        filename=sanitize_filename(payload.filename),
        total_size=payload.size,
        received_bytes=0,
        sha256_client=sha,
        part_path=str(part_path),
    )
    db.add(upload)
    db.commit()
    log_event(
        db,
        f"Début d'envoi : {upload.filename} ({payload.size} octets) depuis {device.name}",
        category="upload",
        device_id=device.id,
        commit=False,
    )
    db.commit()
    return {
        "upload_id": upload.id,
        "chunk_size": chunk_size,
        "received": 0,
        "duplicate": False,
        "expires_hint": "Les envois inachevés sont nettoyés après 24 h.",
    }


@router.get("/pending")
def pending_uploads(device: Device = Depends(get_current_device), db: Session = Depends(get_db)):
    uploads = (
        db.query(Upload)
        .filter(Upload.device_id == device.id)
        .order_by(Upload.created_at.desc())
        .all()
    )
    return [
        {
            "upload_id": upload.id,
            "filename": upload.filename,
            "total_size": upload.total_size,
            "received": upload.received_bytes,
            "created_at": iso_utc(upload.created_at),
        }
        for upload in uploads
    ]


@router.get("/{upload_id}")
def upload_status(
    upload_id: str,
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
):
    upload = _owned_upload(db, upload_id, device)
    part = Path(upload.part_path)
    actual = part.stat().st_size if part.exists() else 0
    return {
        "upload_id": upload.id,
        "filename": upload.filename,
        "total_size": upload.total_size,
        "received": min(upload.received_bytes, actual),
        "complete": upload.received_bytes >= upload.total_size,
    }


@router.post("/{upload_id}/chunk")
async def upload_chunk(
    upload_id: str,
    request: Request,
    offset: int = Query(0, ge=0),
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
):
    upload = _owned_upload(db, upload_id, device)
    if offset != upload.received_bytes:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Offset incorrect. Reprenez à la position indiquée.",
                "received": upload.received_bytes,
            },
        )
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            length = int(content_length)
        except ValueError:
            raise HTTPException(status_code=400, detail="Content-Length invalide.")
        if offset + length > upload.total_size:
            raise HTTPException(status_code=400, detail="Le morceau dépasse la taille totale annoncée.")
        if length > CHUNK_SIZE * 4:
            raise HTTPException(status_code=413, detail="Morceau trop volumineux.")

    part = Path(upload.part_path)
    if not part.exists():
        part.parent.mkdir(parents=True, exist_ok=True)
        part.touch()
    written = 0
    try:
        with open(part, "r+b") as handle:
            handle.seek(offset)
            try:
                async for block in request.stream():
                    if not block:
                        continue
                    if offset + written + len(block) > upload.total_size:
                        handle.truncate(offset)
                        raise HTTPException(status_code=400, detail="Données reçues au-delà de la taille annoncée.")
                    handle.write(block)
                    written += len(block)
            except Exception:
                handle.truncate(offset)
                raise
    except HTTPException:
        raise
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Erreur d'écriture : {exc}") from exc

    if written == 0:
        raise HTTPException(status_code=400, detail="Morceau vide.")
    upload.received_bytes = offset + written
    upload.updated_at = datetime.datetime.utcnow()
    db.commit()
    return {
        "upload_id": upload.id,
        "received": upload.received_bytes,
        "total_size": upload.total_size,
        "complete": upload.received_bytes >= upload.total_size,
    }


@router.post("/{upload_id}/complete")
def complete_upload(
    upload_id: str,
    payload: CompleteIn,
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
):
    upload = _owned_upload(db, upload_id, device)
    if upload.received_bytes < upload.total_size:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Envoi incomplet.",
                "received": upload.received_bytes,
                "total_size": upload.total_size,
            },
        )
    try:
        photo, duplicate = finalize_upload(db, device, upload, payload.sha256 or upload.sha256_client)
    except StorageError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {
        "duplicate": duplicate,
        "photo": serialize_photo(photo),
        "message": "Doublon ignoré : cette photo est déjà sur le serveur."
        if duplicate
        else "Photo enregistrée.",
    }


@router.delete("/{upload_id}")
def cancel_upload(
    upload_id: str,
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
):
    upload = _owned_upload(db, upload_id, device)
    cleanup_upload_file(upload)
    db.delete(upload)
    db.commit()
    return {"ok": True}