"""Données du tableau de bord."""

import datetime

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import runtime
from ..auth import require_admin
from ..config import CONFIG
from ..database import get_db
from ..models import Device, Event, Photo, Upload, User
from ..serializers import device_stats, iso_utc, is_online, serialize_device, serialize_photo
from ..services.network import server_urls, upnp_status, cloudflare_status
from ..services.storage import disk_info

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def dashboard(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    devices = db.query(Device).order_by(Device.name).all()
    stats = device_stats(db, [device.id for device in devices])
    photo_count = db.query(func.count(Photo.id)).scalar() or 0
    total_bytes = db.query(func.coalesce(func.sum(Photo.size), 0)).scalar() or 0
    uploads_pending = db.query(func.count(Upload.id)).scalar() or 0
    recent = (
        db.query(Photo)
        .order_by(Photo.uploaded_at.desc(), Photo.id.desc())
        .limit(12)
        .all()
    )
    events = db.query(Event).order_by(Event.created_at.desc()).limit(8).all()

    # Les jours du graphique sont locaux : on convertit les envois UTC stockés.
    today = datetime.datetime.now().date()
    start = today - datetime.timedelta(days=6)
    start_utc = (
        datetime.datetime.combine(start, datetime.time.min)
        .astimezone()
        .astimezone(datetime.timezone.utc)
        .replace(tzinfo=None)
    )
    activity_rows = (
        db.query(Photo.uploaded_at)
        .filter(Photo.uploaded_at >= start_utc)
        .all()
    )
    buckets = {start + datetime.timedelta(days=i): 0 for i in range(7)}
    for (uploaded_at,) in activity_rows:
        if uploaded_at:
            local_day = uploaded_at.replace(tzinfo=datetime.timezone.utc).astimezone().date()
            if local_day in buckets:
                buckets[local_day] += 1
    activity = [
        {"date": day.isoformat(), "label": day.strftime("%d/%m"), "count": count}
        for day, count in buckets.items()
    ]

    return {
        "server": {
            "name": CONFIG.get("server_name"),
            "version": CONFIG.get("version"),
            "uptime_seconds": runtime.uptime_seconds(),
            "urls": server_urls(),
            "https": CONFIG.get("https_enabled"),
        },
        "counts": {
            "devices": len(devices),
            "active_devices": sum(1 for device in devices if is_online(device)),
            "photos": int(photo_count),
            "bytes": int(total_bytes),
            "pending_uploads": int(uploads_pending),
            "users": db.query(func.count(User.id)).scalar() or 0,
        },
        "disk": disk_info(CONFIG.get("root_dir")),
        "devices": [serialize_device(device, stats.get(device.id)) for device in devices],
        "recent_photos": [serialize_photo(photo) for photo in recent],
        "activity": activity,
        "events": [
            {
                "id": event.id,
                "level": event.level,
                "category": event.category,
                "message": event.message,
                "created_at": iso_utc(event.created_at),
            }
            for event in events
        ],
        "network": {
            "upnp": upnp_status(),
            "cloudflare": cloudflare_status(),
        },
    }