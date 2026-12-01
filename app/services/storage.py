"""Stockage des photos : noms sûrs, EXIF, miniatures, quotas, dossiers."""

import datetime
import hashlib
import mimetypes
import os
import re
import shutil
import uuid
from pathlib import Path

from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from ..config import CONFIG, THUMBS_DIR, UPLOADS_DIR
from ..models import Device, Photo, Upload
from .events import log_event

CHUNK_SIZE = 8 * 1024 * 1024
MAX_FILENAME = 180
INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
WINDOWS_RESERVED = {
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}
IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff",
    ".heic", ".heif", ".avif",
}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv", ".3gp"}


class StorageError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def sanitize_component(value: str, fallback: str = "appareil") -> str:
    """Nettoie un nom de dossier/appareil pour Windows et évite les traversées."""
    value = (value or "").strip().replace(" ", "_")
    value = INVALID_CHARS.sub("_", value)
    value = value.strip(". _")
    if not value:
        value = fallback
    if value.lower() in WINDOWS_RESERVED:
        value = f"_{value}"
    return value[:100]


def sanitize_filename(filename: str) -> str:
    name = Path(filename or "").name
    name = INVALID_CHARS.sub("_", name).strip(". ")
    if not name:
        name = f"photo_{uuid.uuid4().hex[:8]}.jpg"
    stem, ext = os.path.splitext(name)
    stem = stem.strip(". ") or "photo"
    ext = ext[:16]
    if stem.lower() in WINDOWS_RESERVED:
        stem = f"_{stem}"
    return (stem[: MAX_FILENAME - len(ext)] + ext)[:MAX_FILENAME]


def sha256_file(path: Path, block_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(block_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _parse_exif_datetime(value) -> datetime.datetime | None:
    if not value:
        return None
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8", "ignore")
        except Exception:
            return None
    text = str(value).strip().strip("\x00")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    return None


def read_media_metadata(path: Path, filename: str | None = None) -> dict:
    """Retourne mime, dimensions, date de prise de vue (EXIF en priorité)."""
    name = filename or path.name
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    meta = {
        "mime": mime,
        "width": None,
        "height": None,
        "taken_at": None,
        "is_image": False,
    }
    ext = Path(name).suffix.lower()
    try:
        stat = path.stat()
        # Heure locale « murale », comme les dates EXIF : pas de conversion UTC.
        fallback_date = datetime.datetime.fromtimestamp(stat.st_mtime)
    except OSError:
        fallback_date = datetime.datetime.now()

    if ext in IMAGE_EXTENSIONS or mime.startswith("image/"):
        try:
            with Image.open(path) as img:
                meta["is_image"] = True
                try:
                    exif = img.getexif()
                    exif_date = None
                    for tag in (36867, 36868, 306):  # DateTimeOriginal, DateTimeDigitized, DateTime
                        exif_date = _parse_exif_datetime(exif.get(tag))
                        if exif_date:
                            break
                    if exif_date:
                        meta["taken_at"] = exif_date
                except Exception:
                    pass
                try:
                    transposed = ImageOps.exif_transpose(img)
                    meta["width"], meta["height"] = transposed.size
                except Exception:
                    meta["width"], meta["height"] = img.size
                if not mime.startswith("image/"):
                    fmt = (img.format or "jpeg").lower()
                    mime = f"image/{'jpeg' if fmt == 'jpg' else fmt}"
                    meta["mime"] = mime
        except Exception:
            # Format non décodable (ex. HEIC sans plugin) : on conserve le fichier.
            meta["is_image"] = False

    if not meta["taken_at"]:
        meta["taken_at"] = fallback_date
    return meta


def make_thumbnail(source: Path, key: str, max_size: int = 512) -> str | None:
    """Génère une miniature JPEG. Retourne le chemin ou None."""
    try:
        THUMBS_DIR.mkdir(parents=True, exist_ok=True)
        with Image.open(source) as img:
            img = ImageOps.exif_transpose(img)
            if getattr(img, "is_animated", False):
                img.seek(0)
            if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                rgba = img.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.getchannel("A"))
                img = background
            else:
                img = img.convert("RGB")
            img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
            thumb_path = THUMBS_DIR / f"{key[:16]}-{uuid.uuid4().hex[:10]}.jpg"
            img.save(thumb_path, "JPEG", quality=82, optimize=True)
            return str(thumb_path)
    except Exception:
        return None


def device_usage_bytes(db: Session, device_id: int) -> int:
    total = (
        db.query(Photo)
        .filter(Photo.device_id == device_id)
        .with_entities(Photo.size)
        .all()
    )
    return int(sum(row[0] or 0 for row in total))


def quota_bytes_for(device: Device) -> int | None:
    gb = device.quota_gb if device.quota_gb is not None else CONFIG.get("quota_per_device_gb", 0)
    try:
        gb = float(gb or 0)
    except (TypeError, ValueError):
        gb = 0
    if gb <= 0:
        return None
    return int(gb * 1024 ** 3)


def enforce_quota(db: Session, device: Device, additional: int) -> None:
    quota = quota_bytes_for(device)
    if quota is None:
        return
    used = device_usage_bytes(db, device.id)
    if used + additional > quota:
        raise StorageError(
            f"Quota dépassé pour l'appareil « {device.name} » "
            f"({used + additional} octets demandés, quota {quota} octets).",
            status_code=413,
        )


def destination_dir(device: Device, taken_at: datetime.datetime | None) -> Path:
    root = Path(CONFIG.get("root_dir") or Path.cwd())
    date = taken_at or datetime.datetime.now()
    folder = sanitize_component(device.folder or device.name)
    target = root / folder / f"{date.year:04d}" / f"{date.month:02d}"
    target.mkdir(parents=True, exist_ok=True)
    return target


def unique_destination(directory: Path, filename: str) -> Path:
    safe = sanitize_filename(filename)
    candidate = directory / safe
    if not candidate.exists():
        return candidate
    stem, ext = os.path.splitext(safe)
    index = 1
    while True:
        candidate = directory / f"{stem}_{index}{ext}"
        if not candidate.exists():
            return candidate
        index += 1


def cleanup_upload_file(upload: Upload) -> None:
    try:
        part = Path(upload.part_path)
        if part.exists():
            part.unlink()
    except OSError:
        pass


def finalize_upload(
    db: Session,
    device: Device,
    upload: Upload,
    client_sha256: str | None = None,
) -> tuple[Photo, bool]:
    """Valide et déplace un upload terminé. Retourne (photo, doublon)."""
    part = Path(upload.part_path)
    filename = upload.filename
    total_size = upload.total_size
    if not part.exists():
        raise StorageError("Fichier temporaire introuvable. Relancez l'envoi.", 409)
    actual_size = part.stat().st_size
    if actual_size != total_size:
        raise StorageError(
            f"Envoi incomplet : {actual_size}/{total_size} octets reçus.",
            409,
        )

    digest = sha256_file(part)
    if client_sha256 and client_sha256.lower() != digest.lower():
        raise StorageError("Le hash SHA-256 reçu ne correspond pas au fichier.", 400)

    existing = (
        db.query(Photo)
        .filter(Photo.device_id == device.id, Photo.sha256 == digest)
        .first()
    )
    if existing:
        db.delete(upload)
        db.commit()
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        log_event(
            db,
            f"Doublon ignoré : {filename} (SHA-256 déjà présent)",
            category="upload",
            device_id=device.id,
        )
        return existing, True

    enforce_quota(db, device, actual_size)
    meta = read_media_metadata(part, filename)
    taken_at = meta.get("taken_at") or datetime.datetime.now()
    target_dir = destination_dir(device, taken_at)
    target = unique_destination(target_dir, filename)
    thumb_path = None
    moved = False
    try:
        shutil.move(str(part), str(target))
        moved = True
        thumb_path = make_thumbnail(target, digest) if meta.get("is_image") else None
        try:
            ts = taken_at.timestamp()
            os.utime(target, (ts, ts))
        except Exception:
            pass

        photo = Photo(
            device_id=device.id,
            filename=target.name,
            original_filename=sanitize_filename(filename),
            stored_path=str(target),
            thumb_path=thumb_path,
            sha256=digest,
            size=actual_size,
            mime=meta.get("mime"),
            width=meta.get("width"),
            height=meta.get("height"),
            taken_at=taken_at,
            uploaded_at=datetime.datetime.utcnow(),
        )
        db.add(photo)
        db.delete(upload)
        db.commit()
        db.refresh(photo)
        log_event(
            db,
            f"Photo reçue : {target.name} ({actual_size} octets) depuis {device.name}",
            category="upload",
            device_id=device.id,
        )
        return photo, False
    except Exception as exc:
        db.rollback()
        if moved and target.exists():
            try:
                target.unlink()
            except OSError:
                pass
        if thumb_path:
            try:
                Path(thumb_path).unlink(missing_ok=True)
            except OSError:
                pass
        if isinstance(exc, StorageError):
            raise
        raise StorageError(f"Impossible de finaliser l'envoi : {exc}", 500) from exc


def move_device_folder(db: Session, device: Device, new_folder: str) -> None:
    old_component = sanitize_component(device.folder or device.name)
    new_component = sanitize_component(new_folder, device.name)
    if old_component == new_component:
        device.folder = new_component
        db.commit()
        return
    root = Path(CONFIG["root_dir"])
    old_root = root / old_component
    new_root = root / new_component
    new_root.mkdir(parents=True, exist_ok=True)

    photos = db.query(Photo).filter(Photo.device_id == device.id).all()
    moved: list[tuple[Photo, Path]] = []
    try:
        for photo in photos:
            src = Path(photo.stored_path)
            if not src.exists():
                continue
            try:
                rel = src.relative_to(old_root)
            except ValueError:
                continue
            dst = new_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst = unique_destination(dst.parent, dst.name) if dst.exists() else dst
            shutil.move(str(src), str(dst))
            moved.append((photo, src))
            photo.stored_path = str(dst)
        device.folder = new_component
        db.commit()
    except Exception as exc:
        db.rollback()
        for photo, src in moved:
            dst = Path(photo.stored_path)
            if dst.exists():
                try:
                    src.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(dst), str(src))
                except OSError:
                    pass
        raise StorageError(f"Impossible de déplacer le dossier : {exc}", 500) from exc

    try:
        if old_root.exists():
            for child in sorted(old_root.rglob("*"), reverse=True):
                if child.is_dir() and not any(child.iterdir()):
                    child.rmdir()
            if not any(old_root.iterdir()):
                old_root.rmdir()
    except OSError:
        pass


def delete_photo_files(photo: Photo) -> None:
    for value in (photo.stored_path, photo.thumb_path):
        if not value:
            continue
        try:
            Path(value).unlink(missing_ok=True)
        except OSError:
            pass


def delete_device_files(db: Session, device: Device) -> None:
    for upload in list(device.uploads):
        cleanup_upload_file(upload)
    for photo in list(device.photos):
        delete_photo_files(photo)
    root = Path(CONFIG["root_dir"])
    folder = root / sanitize_component(device.folder or device.name)
    try:
        if folder.exists():
            for child in sorted(folder.rglob("*"), reverse=True):
                if child.is_dir() and not any(child.iterdir()):
                    child.rmdir()
            if not any(folder.iterdir()):
                folder.rmdir()
    except OSError:
        pass


def cleanup_old_uploads(db: Session, max_age_hours: int = 24) -> int:
    limit = datetime.datetime.utcnow() - datetime.timedelta(hours=max_age_hours)
    old = db.query(Upload).filter(Upload.updated_at < limit).all()
    for upload in old:
        cleanup_upload_file(upload)
        db.delete(upload)
    if old:
        db.commit()
    return len(old)


def disk_info(root: str | None = None) -> dict:
    path = Path(root or CONFIG.get("root_dir") or ".")
    try:
        path.mkdir(parents=True, exist_ok=True)
        usage = shutil.disk_usage(path)
        return {
            "path": str(path),
            "total": usage.total,
            "used": usage.used,
            "free": usage.free,
            "percent": round((usage.used / usage.total) * 100, 1) if usage.total else 0,
        }
    except OSError as exc:
        return {"path": str(path), "total": 0, "used": 0, "free": 0, "percent": 0, "error": str(exc)}