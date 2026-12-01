"""Paramètres, état système, journal et actions de maintenance."""

import base64
import io
import os
import platform
import sys
import tempfile
import threading
from pathlib import Path

import qrcode
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import runtime
from ..auth import require_admin
from ..config import CERT_DIR, CONFIG, DB_FILE, save_config, update_config
from ..database import get_db
from ..models import Event, User
from ..schemas import EventOut, SettingsIn
from ..services.events import log_event
from ..services.network import (
    cert_info,
    cloudflare_status,
    find_cloudflared,
    generate_self_signed_cert,
    server_urls,
    start_cloudflare,
    start_upnp,
    stop_cloudflare,
    stop_upnp,
    upnp_status,
)
from ..services.storage import disk_info

router = APIRouter(tags=["settings"])

RESTART_KEYS = {
    "host", "port", "https_enabled", "tls_mode", "cert_file", "key_file",
    "cloudflare_enabled", "cloudflare_token", "cloudflare_hostname",
}


def safe_config() -> dict:
    data = dict(CONFIG)
    token = data.pop("cloudflare_token", "") or ""
    data["cloudflare_token_set"] = bool(token)
    data["cloudflare_token_preview"] = f"••••{token[-4:]}" if token else ""
    return data


def _validate_root_dir(value: str) -> str:
    path = Path(os.path.expandvars(os.path.expanduser(value))).resolve()
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path, prefix=".caudyclood-", delete=True):
            pass
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"Dossier racine inaccessible : {exc}") from exc
    return str(path)


@router.get("/api/settings")
def get_settings(_admin: User = Depends(require_admin)):
    return safe_config()


@router.patch("/api/settings")
def patch_settings(
    payload: SettingsIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    patch = payload.model_dump(exclude_unset=True)
    if not patch:
        return {"settings": safe_config(), "restart_required": False}
    old = dict(CONFIG)
    restart_required = False

    if "root_dir" in patch:
        patch["root_dir"] = _validate_root_dir(patch["root_dir"])
    if "port" in patch:
        try:
            int(patch["port"])
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Port invalide.")
    if "tls_mode" in patch and patch["tls_mode"] not in ("selfsigned", "custom", "cloudflare"):
        raise HTTPException(status_code=400, detail="Mode TLS invalide.")
    if patch.get("tls_mode") == "custom":
        cert = patch.get("cert_file", CONFIG.get("cert_file"))
        key = patch.get("key_file", CONFIG.get("key_file"))
        if not cert or not key or not Path(cert).exists() or not Path(key).exists():
            raise HTTPException(status_code=400, detail="Certificat ou clé introuvable.")
    if "cloudflare_token" in patch and not patch["cloudflare_token"]:
        patch.pop("cloudflare_token")
    if "cloudflare_hostname" in patch:
        patch["cloudflare_hostname"] = (patch["cloudflare_hostname"] or "").strip()

    for key in RESTART_KEYS:
        if key in patch and patch[key] != old.get(key):
            restart_required = True
    if "https_enabled" in patch and patch["https_enabled"]:
        try:
            generate_self_signed_cert()
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Génération du certificat impossible : {exc}") from exc

    update_config(patch)
    log_event(
        db,
        f"Paramètres modifiés par {admin.username} : {', '.join(sorted(patch.keys()))}",
        category="settings",
    )
    if restart_required and runtime.SERVER_CONTROLLER is not None:
        controller = runtime.SERVER_CONTROLLER

        def _deferred_restart():
            import time
            time.sleep(1.2)
            controller.restart()

        threading.Thread(target=_deferred_restart, daemon=True, name="caudyclood-settings-restart").start()
    return {
        "settings": safe_config(),
        "restart_required": restart_required,
        "message": (
            "Paramètres enregistrés. Redémarrage automatique du serveur en cours."
            if restart_required and runtime.SERVER_CONTROLLER is not None
            else "Redémarrage du serveur nécessaire."
            if restart_required
            else "Paramètres enregistrés."
        ),
    }


@router.post("/api/settings/restart")
def restart_server(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    controller = runtime.SERVER_CONTROLLER
    if controller is None:
        raise HTTPException(
            status_code=503,
            detail="Redémarrage disponible uniquement lorsque le serveur est lancé via run.bat ou l'exe.",
        )
    log_event(db, f"Redémarrage demandé par {admin.username}", category="system")

    def _do_restart():
        import time
        time.sleep(1.0)
        controller.restart()

    threading.Thread(target=_do_restart, daemon=True, name="caudyclood-restart").start()
    return {
        "ok": True,
        "message": "Redémarrage en cours. Reconnectez-vous dans quelques secondes.",
        "urls": server_urls(),
    }


@router.get("/api/system/status")
def system_status(_admin: User = Depends(require_admin)):
    tls_mode = CONFIG.get("tls_mode", "selfsigned")
    cert_path = CONFIG.get("cert_file") if tls_mode == "custom" else str(CERT_DIR / "server.crt")
    return {
        "server": {
            "name": CONFIG.get("server_name"),
            "version": CONFIG.get("version"),
            "host": CONFIG.get("host"),
            "port": CONFIG.get("port"),
            "https": CONFIG.get("https_enabled"),
            "urls": server_urls(),
            "uptime_seconds": runtime.uptime_seconds(),
        },
        "python": sys.version,
        "platform": platform.platform(),
        "disk": disk_info(CONFIG.get("root_dir")),
        "database": {
            "path": str(DB_FILE),
            "size": DB_FILE.stat().st_size if DB_FILE.exists() else 0,
        },
        "certificate": cert_info(cert_path),
        "upnp": upnp_status(),
        "cloudflare": cloudflare_status(),
        "cloudflared_installed": bool(find_cloudflared()),
        "firewall_help": (
            "Si l'ouverture automatique UPnP échoue, ouvrez le port dans le pare-feu Windows "
            "et créez une redirection de port sur votre box : "
            f"TCP {CONFIG.get('port')} vers l'IP locale du serveur."
        ),
    }


@router.post("/api/system/upnp/retry")
def upnp_retry(_admin: User = Depends(require_admin)):
    stop_upnp()
    start_upnp()
    return {"ok": True, "status": upnp_status()}


@router.post("/api/system/cloudflare/start")
def cloudflare_start(_admin: User = Depends(require_admin)):
    start_cloudflare()
    return {"ok": True, "status": cloudflare_status()}


@router.post("/api/system/cloudflare/stop")
def cloudflare_stop(_admin: User = Depends(require_admin)):
    stop_cloudflare()
    return {"ok": True, "status": cloudflare_status()}


@router.post("/api/system/regenerate-cert")
def regenerate_cert(_admin: User = Depends(require_admin)):
    try:
        cert, key = generate_self_signed_cert(force=True)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    update_config({"cert_file": cert, "key_file": key, "tls_mode": "selfsigned"})
    return {
        "ok": True,
        "certificate": cert_info(cert),
        "message": "Certificat régénéré. Redémarrez le serveur pour l'utiliser.",
    }


@router.get("/api/system/qr")
def system_qr(url: str = Query(..., min_length=8, max_length=2048), _admin: User = Depends(require_admin)):
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL invalide.")
    img = qrcode.make(url, box_size=8, border=2)
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return {
        "url": url,
        "qr_data_url": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii"),
    }


@router.get("/api/events", response_model=list[EventOut])
def list_events(
    level: str | None = Query(None),
    category: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    query = db.query(Event)
    if level:
        query = query.filter(Event.level == level)
    if category:
        query = query.filter(Event.category == category)
    return (
        query.order_by(Event.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )