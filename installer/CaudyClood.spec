# -*- mode: python ; coding: utf-8 -*-
"""Spécification PyInstaller du serveur CaudyClood."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent
ICON = ROOT / "installer" / "caudyclood.ico"

hiddenimports = []
for package in ("uvicorn", "pystray", "PIL", "sqlalchemy", "fastapi", "jinja2", "qrcode", "bcrypt", "jwt", "multipart"):
    try:
        hiddenimports += collect_submodules(package)
    except Exception:
        pass
hiddenimports += ["win32api", "win32con", "win32gui", "win32timezone", "PIL._tkinter_finder"]

a = Analysis(
    [str(ROOT / "run_server.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "app" / "templates"), "app/templates"),
        (str(ROOT / "app" / "static"), "app/static"),
        (str(ROOT / "pwa"), "pwa"),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "tests"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="CaudyClood",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON) if ICON.exists() else None,
)
