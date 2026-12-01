"""Schémas Pydantic de l'API."""

import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    is_admin: bool
    created_at: Optional[datetime.datetime] = None
    last_login: Optional[datetime.datetime] = None


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=4, max_length=72)


class UserCreateIn(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=72)
    is_admin: bool = False


class UserUpdateIn(BaseModel):
    password: Optional[str] = Field(default=None, min_length=4, max_length=72)
    is_admin: Optional[bool] = None


class DeviceCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    folder: Optional[str] = Field(default=None, max_length=128)
    platform: str = Field(default="unknown", max_length=32)
    quota_gb: Optional[float] = Field(default=None, ge=0)


class DeviceUpdateIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    folder: Optional[str] = Field(default=None, min_length=1, max_length=128)
    quota_gb: Optional[float] = Field(default=None, ge=0)
    platform: Optional[str] = Field(default=None, max_length=32)


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    folder: str
    token_prefix: str
    platform: str
    paired_at: Optional[datetime.datetime] = None
    last_seen: Optional[datetime.datetime] = None
    quota_gb: Optional[float] = None
    revoked: bool
    online: bool = False
    photo_count: int = 0
    bytes_used: int = 0
    quota_bytes: Optional[int] = None


class DeviceCreatedOut(DeviceOut):
    token: str
    pairing_url: str
    qr_data_url: str


class UploadInitIn(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0, le=20 * 1024 * 1024 * 1024)
    sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)
    mime: Optional[str] = Field(default=None, max_length=128)
    # Taille de morceau souhaitée par le client. Le serveur la borne pour
    # éviter qu'un réseau mobile lent ne dépasse le délai d'envoi.
    chunk_size: Optional[int] = Field(default=None, ge=128 * 1024, le=8 * 1024 * 1024)


class UploadInitOut(BaseModel):
    upload_id: Optional[str] = None
    chunk_size: int = 8 * 1024 * 1024
    received: int = 0
    duplicate: bool = False
    photo: Optional[dict] = None
    expires_hint: Optional[str] = None


class UploadStatusOut(BaseModel):
    upload_id: str
    filename: str
    total_size: int
    received: int
    complete: bool = False


class CompleteIn(BaseModel):
    sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)


class PhotoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    device_id: int
    device_name: Optional[str] = None
    filename: str
    original_filename: Optional[str] = None
    sha256: str
    size: int
    mime: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    taken_at: Optional[datetime.datetime] = None
    uploaded_at: Optional[datetime.datetime] = None
    thumb_url: Optional[str] = None
    file_url: Optional[str] = None


class PhotoPage(BaseModel):
    items: list[PhotoOut]
    total: int
    page: int
    page_size: int
    pages: int


class SettingsIn(BaseModel):
    server_name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    host: Optional[str] = Field(default=None, max_length=64)
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    root_dir: Optional[str] = Field(default=None, min_length=1, max_length=1024)
    quota_per_device_gb: Optional[float] = Field(default=None, ge=0)
    https_enabled: Optional[bool] = None
    tls_mode: Optional[str] = None
    cert_file: Optional[str] = None
    key_file: Optional[str] = None
    upnp_enabled: Optional[bool] = None
    upnp_external_port: Optional[int] = Field(default=None, ge=0, le=65535)
    cloudflare_enabled: Optional[bool] = None
    cloudflare_token: Optional[str] = None
    cloudflare_hostname: Optional[str] = None
    auto_open_browser: Optional[bool] = None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    level: str
    category: str
    message: str
    device_id: Optional[int] = None
    created_at: Optional[datetime.datetime] = None