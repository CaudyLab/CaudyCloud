"""Modèles SQLAlchemy."""

import datetime
import uuid

from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, ForeignKey, BigInteger, Text, Float,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .database import Base


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def new_uuid():
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    is_admin = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=now_utc, nullable=False)
    last_login = Column(DateTime, nullable=True)


class Device(Base):
    __tablename__ = "devices"
    id = Column(Integer, primary_key=True)
    name = Column(String(128), unique=True, nullable=False)
    folder = Column(String(128), unique=True, nullable=False)
    token_hash = Column(String(128), nullable=False, index=True)
    token_prefix = Column(String(16), nullable=False)
    platform = Column(String(32), default="unknown", nullable=False)
    paired_at = Column(DateTime, default=now_utc, nullable=False)
    last_seen = Column(DateTime, nullable=True)
    quota_gb = Column(Float, nullable=True)
    revoked = Column(Boolean, default=False, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    photos = relationship("Photo", back_populates="device", cascade="all, delete-orphan")
    uploads = relationship("Upload", back_populates="device", cascade="all, delete-orphan")


class Photo(Base):
    __tablename__ = "photos"
    id = Column(Integer, primary_key=True)
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    stored_path = Column(String(1024), nullable=False)
    thumb_path = Column(String(1024), nullable=True)
    original_filename = Column(String(255), nullable=True)
    sha256 = Column(String(64), nullable=False, index=True)
    size = Column(BigInteger, nullable=False)
    mime = Column(String(128), nullable=True)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    taken_at = Column(DateTime, nullable=True)
    uploaded_at = Column(DateTime, default=now_utc, nullable=False)

    device = relationship("Device", back_populates="photos")

    __table_args__ = (
        UniqueConstraint("device_id", "sha256", name="uq_device_sha256"),
    )


class Upload(Base):
    __tablename__ = "uploads"
    id = Column(String(64), primary_key=True, default=new_uuid)
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    total_size = Column(BigInteger, nullable=False)
    received_bytes = Column(BigInteger, default=0, nullable=False)
    sha256_client = Column(String(64), nullable=True)
    part_path = Column(String(1024), nullable=False)
    created_at = Column(DateTime, default=now_utc, nullable=False)
    updated_at = Column(DateTime, default=now_utc, onupdate=now_utc, nullable=False)

    device = relationship("Device", back_populates="uploads")


class Event(Base):
    __tablename__ = "events"
    id = Column(Integer, primary_key=True)
    level = Column(String(16), default="info", nullable=False)
    category = Column(String(32), default="system", nullable=False)
    message = Column(Text, nullable=False)
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=True)
    created_at = Column(DateTime, default=now_utc, nullable=False)