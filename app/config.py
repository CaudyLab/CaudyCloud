"""Configuration persistante de CaudyClood (fichier JSON)."""

import os
import json
from pathlib import Path


def _data_dir() -> Path:
    env = os.getenv("CAUDYCLOUD_DATA") or os.getenv("CAUDYCLOUD_DATA_DIR")
    if env:
        return Path(env).expanduser().resolve()
    if os.name == "nt":
        base = os.getenv("PROGRAMDATA", "C:\\ProgramData")
        return (Path(base) / "CaudyClood").resolve()
    return (Path.home() / ".caudyclood").resolve()


DATA_DIR = _data_dir()
CONFIG_FILE = DATA_DIR / "config.json"
DB_FILE = DATA_DIR / "caudyclood.db"
CERT_DIR = DATA_DIR / "certs"
UPLOADS_DIR = DATA_DIR / "uploads"
THUMBS_DIR = DATA_DIR / "thumbnails"
SECRET_FILE = DATA_DIR / "jwt.key"

DEFAULT_CONFIG = {
    "server_name": "CaudyClood",
    "host": "0.0.0.0",
    "port": 8443,
    "root_dir": "",
    "quota_per_device_gb": 0,
    "https_enabled": True,
    "tls_mode": "selfsigned",  # selfsigned | custom | cloudflare
    "cert_file": "",
    "key_file": "",
    "upnp_enabled": True,
    "upnp_external_port": 0,
    "cloudflare_enabled": False,
    "cloudflare_token": "",
    "cloudflare_hostname": "",
    "admin_username": "admin",
    "first_run": True,
    "auto_open_browser": False,
    "version": "1.0.0",
}


def _ensure_dirs():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    _ensure_dirs()
    if not CONFIG_FILE.exists():
        cfg = dict(DEFAULT_CONFIG)
        cfg["root_dir"] = str(DATA_DIR / "photos")
        save_config(cfg)
        return cfg
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        cfg = {}
    merged = dict(DEFAULT_CONFIG)
    merged.update(cfg or {})
    if not merged.get("root_dir"):
        merged["root_dir"] = str(DATA_DIR / "photos")
    save_config(merged)
    return merged


def save_config(cfg: dict) -> None:
    _ensure_dirs()
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


CONFIG = load_config()


def get_config() -> dict:
    return CONFIG


def update_config(patch: dict) -> dict:
    global CONFIG
    CONFIG.update(patch or {})
    save_config(CONFIG)
    return CONFIG


def jwt_secret() -> str:
    _ensure_dirs()
    if SECRET_FILE.exists():
        return SECRET_FILE.read_text(encoding="utf-8").strip()
    import secrets
    s = secrets.token_hex(32)
    SECRET_FILE.write_text(s, encoding="utf-8")
    try:
        os.chmod(SECRET_FILE, 0o600)
    except Exception:
        pass
    return s