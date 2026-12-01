"""Couche base de données SQLAlchemy."""

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from .config import CONFIG, DATA_DIR, DB_FILE, save_config

DATA_DIR.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    f"sqlite:///{DB_FILE}",
    connect_args={"check_same_thread": False},
    future=True,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Crée les tables et le compte administrateur initial."""
    from . import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    from .security import hash_password
    from .models import User

    db = SessionLocal()
    try:
        username = CONFIG.get("admin_username", "admin")
        if not db.query(User).filter(User.username == username).first():
            password = os.getenv("CAUDYCLOUD_ADMIN_PASSWORD", "admin")
            user = User(
                username=username,
                password_hash=hash_password(password),
                is_admin=True,
            )
            db.add(user)
            db.commit()
            CONFIG["first_run"] = False
            save_config(CONFIG)
    finally:
        db.close()
