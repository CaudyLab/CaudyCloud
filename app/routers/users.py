"""Gestion des utilisateurs (administrateurs)."""

import re

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import get_current_user, require_admin
from ..database import get_db
from ..models import User
from ..schemas import UserCreateIn, UserOut, UserUpdateIn
from ..security import hash_password
from ..services.events import log_event

router = APIRouter(prefix="/api/users", tags=["users"])
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.@-]{2,64}$")


def _admin_count(db: Session, exclude_id: int | None = None) -> int:
    query = db.query(User).filter(User.is_admin.is_(True))
    if exclude_id is not None:
        query = query.filter(User.id != exclude_id)
    return query.count()


@router.get("", response_model=list[UserOut])
def list_users(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(User).order_by(User.username).all()


@router.post("", response_model=UserOut, status_code=201)
def create_user(
    payload: UserCreateIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    username = payload.username.strip()
    if not USERNAME_RE.match(username):
        raise HTTPException(
            status_code=400,
            detail="Nom d'utilisateur invalide (2-64 caractères : lettres, chiffres, . _ @ -).",
        )
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="Ce nom d'utilisateur existe déjà.")
    try:
        user = User(
            username=username,
            password_hash=hash_password(payload.password),
            is_admin=payload.is_admin,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.add(user)
    db.commit()
    db.refresh(user)
    log_event(db, f"Utilisateur « {username} » créé par {admin.username}", category="users")
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdateIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable.")
    if payload.is_admin is not None:
        if user.is_admin and not payload.is_admin and _admin_count(db, user.id) == 0:
            raise HTTPException(status_code=400, detail="Impossible de retirer le dernier administrateur.")
        user.is_admin = payload.is_admin
    if payload.password:
        try:
            user.password_hash = hash_password(payload.password)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    db.refresh(user)
    log_event(db, f"Utilisateur « {user.username} » modifié par {admin.username}", category="users")
    return user


@router.delete("/{user_id}")
def delete_user(
    user_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable.")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="Vous ne pouvez pas supprimer votre propre compte.")
    if user.is_admin and _admin_count(db, user.id) == 0:
        raise HTTPException(status_code=400, detail="Impossible de supprimer le dernier administrateur.")
    username = user.username
    db.delete(user)
    db.commit()
    log_event(db, f"Utilisateur « {username} » supprimé par {admin.username}", category="users")
    return {"ok": True}