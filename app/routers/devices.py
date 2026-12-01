"""Gestion des appareils et appairage par QR code."""

import base64
import io

import qrcode
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..auth import require_admin
from ..config import CONFIG
from ..database import get_db
from ..models import Device, User
from ..schemas import DeviceCreateIn, DeviceUpdateIn
from ..security import device_token_prefix, generate_device_token, hash_device_token
from ..serializers import device_stats, serialize_device
from ..services.events import log_event
from ..services.network import get_local_ip
from ..services.storage import (
    StorageError,
    delete_device_files,
    move_device_folder,
    sanitize_component,
)

router = APIRouter(prefix="/api/devices", tags=["devices"])


def qr_data_url(value: str) -> str:
    img = qrcode.make(value, box_size=8, border=2)
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def pairing_base_url(request: Request) -> str:
    cf_host = (CONFIG.get("cloudflare_hostname") or "").strip()
    if cf_host:
        return f"https://{cf_host}"
    forwarded_proto = request.headers.get("x-forwarded-proto")
    forwarded_host = request.headers.get("x-forwarded-host")
    scheme = forwarded_proto or request.url.scheme or "http"
    hostname = (forwarded_host or request.url.hostname or "").split(":")[0]
    port = request.url.port
    if forwarded_host and ":" in forwarded_host:
        try:
            port = int(forwarded_host.rsplit(":", 1)[1])
        except ValueError:
            port = request.url.port
    if hostname in ("localhost", "127.0.0.1", "::1", ""):
        hostname = get_local_ip()
        scheme = "https" if CONFIG.get("https_enabled", True) else "http"
        port = int(CONFIG.get("port", 8443))
    if not port:
        port = 443 if scheme == "https" else 80
    default_port = (scheme == "https" and port == 443) or (scheme == "http" and port == 80)
    netloc = hostname if default_port else f"{hostname}:{port}"
    return f"{scheme}://{netloc}"


def build_pairing_url(request: Request, token: str) -> str:
    return f"{pairing_base_url(request)}/pwa/#pair={token}"


def _ensure_unique(db: Session, name: str | None, folder: str | None, exclude_id: int | None = None):
    if name:
        query = db.query(Device).filter(Device.name == name)
        if exclude_id:
            query = query.filter(Device.id != exclude_id)
        if query.first():
            raise HTTPException(status_code=409, detail="Un appareil porte déjà ce nom.")
    if folder:
        query = db.query(Device).filter(Device.folder == folder)
        if exclude_id:
            query = query.filter(Device.id != exclude_id)
        if query.first():
            raise HTTPException(status_code=409, detail="Ce dossier est déjà utilisé par un autre appareil.")


@router.get("")
def list_devices(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    devices = db.query(Device).order_by(Device.name).all()
    stats = device_stats(db, [d.id for d in devices])
    return [serialize_device(device, stats.get(device.id)) for device in devices]


@router.post("", status_code=201)
def create_device(
    payload: DeviceCreateIn,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Le nom de l'appareil est requis.")
    _ensure_unique(db, name, None)
    folder = sanitize_component(payload.folder or name, name)
    if payload.folder:
        _ensure_unique(db, None, folder)
    else:
        base = folder
        index = 2
        while db.query(Device).filter(Device.folder == folder).first():
            folder = f"{base}-{index}"
            index += 1
    token = generate_device_token()
    device = Device(
        name=name,
        folder=folder,
        token_hash=hash_device_token(token),
        token_prefix=device_token_prefix(token),
        platform=(payload.platform or "unknown")[:32],
        quota_gb=payload.quota_gb,
        created_by=admin.id,
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    pairing_url = build_pairing_url(request, token)
    log_event(db, f"Appareil « {name} » créé (dossier {folder})", category="devices", device_id=device.id)
    result = serialize_device(device)
    result.update({
        "token": token,
        "pairing_url": pairing_url,
        "qr_data_url": qr_data_url(pairing_url),
    })
    return result


@router.get("/{device_id}")
def get_device(
    device_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Appareil introuvable.")
    stats = device_stats(db, [device.id])
    return serialize_device(device, stats.get(device.id))


@router.patch("/{device_id}")
def update_device(
    device_id: int,
    payload: DeviceUpdateIn,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Appareil introuvable.")

    new_name = payload.name.strip() if payload.name else None
    new_folder = sanitize_component(payload.folder, new_name or device.name) if payload.folder else None

    if new_name and new_name != device.name:
        _ensure_unique(db, new_name, None, exclude_id=device.id)
        old_default = sanitize_component(device.name)
        if payload.folder is None and device.folder == old_default:
            new_folder = sanitize_component(new_name, new_name)
            _ensure_unique(db, None, new_folder, exclude_id=device.id)

    if new_folder and new_folder != device.folder:
        _ensure_unique(db, None, new_folder, exclude_id=device.id)
        try:
            move_device_folder(db, device, new_folder)
        except StorageError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    if new_name:
        device.name = new_name
    if "quota_gb" in payload.model_fields_set:
        device.quota_gb = payload.quota_gb
    if payload.platform:
        device.platform = payload.platform[:32]
    db.commit()
    db.refresh(device)
    stats = device_stats(db, [device.id])
    log_event(db, f"Appareil « {device.name} » modifié", category="devices", device_id=device.id)
    return serialize_device(device, stats.get(device.id))


@router.post("/{device_id}/reset-token")
def reset_token(
    device_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Appareil introuvable.")
    token = generate_device_token()
    device.token_hash = hash_device_token(token)
    device.token_prefix = device_token_prefix(token)
    device.revoked = False
    db.commit()
    pairing_url = build_pairing_url(request, token)
    log_event(
        db,
        f"Jeton réinitialisé pour « {device.name} » par {admin.username}",
        category="security",
        device_id=device.id,
    )
    return {
        "token": token,
        "token_prefix": device.token_prefix,
        "pairing_url": pairing_url,
        "qr_data_url": qr_data_url(pairing_url),
    }


@router.post("/{device_id}/revoke")
def revoke_device(
    device_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Appareil introuvable.")
    device.revoked = True
    db.commit()
    log_event(
        db,
        f"Appareil « {device.name} » révoqué par {admin.username}",
        category="security",
        device_id=device.id,
    )
    return {"ok": True, "message": "Appareil révoqué. Son jeton ne fonctionne plus."}


@router.delete("/{device_id}")
def delete_device(
    device_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Appareil introuvable.")
    name = device.name
    delete_device_files(db, device)
    db.delete(device)
    db.commit()
    log_event(
        db,
        f"Appareil « {name} » supprimé (photos et dossier) par {admin.username}",
        category="devices",
    )
    return {"ok": True}