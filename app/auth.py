"""Dépendances d'authentification FastAPI."""

import datetime

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import Device, User
from .security import decode_access_token, hash_device_token

COOKIE_NAME = "caudyclood_token"
bearer_scheme = HTTPBearer(auto_error=False)


def _extract_bearer(request: Request, credentials: HTTPAuthorizationCredentials | None) -> str | None:
    if credentials and credentials.scheme.lower() == "bearer":
        return credentials.credentials
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return None


def user_from_request(request: Request, db: Session) -> User | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        token = _extract_bearer(request, None)
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload:
        return None
    try:
        user_id = int(payload.get("sub", "0"))
    except (TypeError, ValueError):
        return None
    return db.get(User, user_id)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    token = request.cookies.get(COOKIE_NAME) or _extract_bearer(request, credentials)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentification requise.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Session expirée ou invalide.")
    try:
        user = db.get(User, int(payload["sub"]))
    except (TypeError, ValueError, KeyError):
        user = None
    if not user:
        raise HTTPException(status_code=401, detail="Utilisateur introuvable.")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Droits administrateur requis.")
    return user


def device_from_token(db: Session, token: str | None) -> Device | None:
    if not token:
        return None
    device = (
        db.query(Device)
        .filter(Device.token_hash == hash_device_token(token), Device.revoked.is_(False))
        .first()
    )
    if not device:
        return None
    now = datetime.datetime.utcnow()
    if not device.last_seen or (now - device.last_seen).total_seconds() > 60:
        device.last_seen = now
        db.commit()
        db.refresh(device)
    return device


def get_current_device(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Device:
    token = _extract_bearer(request, credentials) or request.headers.get("X-Device-Token")
    if not token:
        raise HTTPException(status_code=401, detail="Jeton d'appareil requis.")
    device = device_from_token(db, token)
    if not device:
        raise HTTPException(status_code=401, detail="Jeton d'appareil invalide ou révoqué.")
    return device


def any_principal(request: Request, db: Session):
    """Retourne ("user", User) ou ("device", Device) ou (None, None)."""
    user = user_from_request(request, db)
    if user:
        return "user", user
    token = _extract_bearer(request, None) or request.headers.get("X-Device-Token")
    device = device_from_token(db, token)
    if device:
        return "device", device
    return None, None