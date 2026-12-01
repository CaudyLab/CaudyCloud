"""Hachage des mots de passe, JWT et jetons d'appareils."""

import datetime
import hashlib
import secrets

import bcrypt
import jwt

from .config import jwt_secret

JWT_ALGORITHM = "HS256"
JWT_TTL_MINUTES = 60 * 24 * 7  # 7 jours


def hash_password(password: str) -> str:
    if not password or len(password) < 4:
        raise ValueError("Le mot de passe doit contenir au moins 4 caractères.")
    raw = password.encode("utf-8")
    if len(raw) > 72:
        raise ValueError("Le mot de passe ne doit pas dépasser 72 octets.")
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_access_token(user_id: int, username: str, is_admin: bool) -> str:
    now = datetime.datetime.now(datetime.timezone.utc)
    payload = {
        "sub": str(user_id),
        "username": username,
        "admin": bool(is_admin),
        "iat": now,
        "exp": now + datetime.timedelta(minutes=JWT_TTL_MINUTES),
        "iss": "caudyclood",
    }
    return jwt.encode(payload, jwt_secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    try:
        return jwt.decode(
            token,
            jwt_secret(),
            algorithms=[JWT_ALGORITHM],
            issuer="caudyclood",
            options={"require": ["exp", "sub"]},
        )
    except Exception:
        return None


def generate_device_token() -> str:
    return secrets.token_urlsafe(32)


def hash_device_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def device_token_prefix(token: str) -> str:
    return token[:8]


def new_secret_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)