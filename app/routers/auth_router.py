"""Authentification web (JWT en cookie HttpOnly)."""

import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from ..auth import COOKIE_NAME, get_current_user
from ..database import get_db
from ..models import User
from ..schemas import ChangePasswordIn, LoginIn, UserOut
from ..security import create_access_token, hash_password, verify_password
from ..services.events import log_event

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=UserOut)
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.username.strip()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        log_event(
            db,
            f"Échec de connexion pour « {payload.username} » depuis {request.client.host if request.client else '?'}",
            level="warning",
            category="auth",
        )
        raise HTTPException(status_code=401, detail="Identifiant ou mot de passe incorrect.")
    user.last_login = datetime.datetime.utcnow()
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id, user.username, user.is_admin)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=60 * 60 * 24 * 7,
        path="/",
    )
    log_event(db, f"Connexion de « {user.username} »", category="auth")
    return user


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/change-password")
def change_password(
    payload: ChangePasswordIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Mot de passe actuel incorrect.")
    try:
        user.password_hash = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    log_event(db, f"Mot de passe modifié pour « {user.username} »", category="auth")
    return {"ok": True, "message": "Mot de passe modifié."}