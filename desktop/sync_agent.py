"""CaudyClood - agent de synchronisation Windows.

Surveille un ou plusieurs dossiers, envoie les nouvelles photos et vidéos au
serveur CaudyClood, affiche une icône dans la zone de notification et peut
démarrer automatiquement avec Windows.

Usage :
    python desktop/sync_agent.py                 # icône de notification
    python desktop/sync_agent.py --no-tray       # console
    python desktop/sync_agent.py --once          # une passe puis sortie
    python desktop/sync_agent.py --settings      # fenêtre de configuration
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import subprocess
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

APP_NAME = "CaudyCloodAgent"
MEDIA_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff",
    ".heic", ".heif", ".avif",
    ".mp4", ".m4v", ".mov", ".avi", ".mkv", ".webm", ".3gp",
}
EXCLUDED_NAMES = {"thumbs.db", "desktop.ini", ".ds_store"}
CHUNK_SIZE = 8 * 1024 * 1024
HASH_CHUNK = 4 * 1024 * 1024


def config_dir() -> Path:
    base = os.getenv("LOCALAPPDATA") or os.getenv("APPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Local"
    return root / APP_NAME


CONFIG_DIR = config_dir()
CONFIG_FILE = CONFIG_DIR / "config.json"
STATE_FILE = CONFIG_DIR / "state.json"
LOG_FILE = CONFIG_DIR / "agent.log"

DEFAULT_CONFIG = {
    "server_url": "",
    "token": "",
    "folders": [],
    "interval_seconds": 30,
    "include_subfolders": True,
    "auto_start": True,
    "verify_tls": False,
    "paused": False,
    "chunk_size": CHUNK_SIZE,
}


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def load_config() -> dict:
    config = dict(DEFAULT_CONFIG)
    config.update(load_json(CONFIG_FILE, {}) or {})
    return config


def save_config(config: dict) -> None:
    save_json(CONFIG_FILE, config)


def normalize_server_url(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if not value.lower().startswith(("http://", "https://")):
        value = "https://" + value
    return value.rstrip("/")


def setup_logging(verbose: bool = False) -> logging.Logger:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("caudyclood-agent")
    if logger.handlers:
        return logger
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    handler = RotatingFileHandler(LOG_FILE, maxBytes=1024 * 1024, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(handler)
    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
        logger.addHandler(console)
    return logger


def set_autostart(enabled: bool) -> None:
    if os.name != "nt":
        return
    try:
        import winreg
    except ImportError:
        return
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
    except OSError:
        return
    try:
        if enabled:
            if getattr(sys, "frozen", False):
                command = f'"{sys.executable}"'
            else:
                script = Path(__file__).resolve()
                command = f'"{sys.executable}" "{script}"'
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
    finally:
        key.Close()


def autostart_enabled() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
    except ImportError:
        return False
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ)
        try:
            winreg.QueryValueEx(key, APP_NAME)
            return True
        finally:
            key.Close()
    except OSError:
        return False


def is_media(path: Path) -> bool:
    return path.suffix.lower() in MEDIA_EXTENSIONS and path.name.lower() not in EXCLUDED_NAMES


class SyncAgent:
    def __init__(self, config: dict | None = None):
        self.config = config or load_config()
        self.logger = logging.getLogger("caudyclood-agent")
        self.state = load_json(STATE_FILE, {"files": {}})
        self.state.setdefault("files", {})
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.notify_callback = None
        self.last_result = ""
        self.syncing = False
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------
    def reload_config(self) -> None:
        self.config = load_config()

    @property
    def paused(self) -> bool:
        return bool(self.config.get("paused"))

    def toggle_pause(self) -> None:
        self.config["paused"] = not self.paused
        save_config(self.config)
        self.notify("Synchronisation " + ("en pause" if self.paused else "reprise") + ".")

    def notify(self, message: str) -> None:
        self.logger.info(message)
        if callable(self.notify_callback):
            try:
                self.notify_callback(message)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Réseau
    # ------------------------------------------------------------------
    def _request(self, method: str, path: str, **kwargs):
        base = normalize_server_url(self.config.get("server_url", ""))
        if not base:
            raise RuntimeError("Adresse du serveur non configurée.")
        token = self.config.get("token", "")
        if not token:
            raise RuntimeError("Jeton d'appareil non configuré.")
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = "Bearer " + token
        verify = bool(self.config.get("verify_tls", False))
        return self.session.request(method, base + path, headers=headers, verify=verify, **kwargs)

    def test_connection(self) -> tuple[bool, str]:
        try:
            response = self._request("GET", "/api/device/ping", timeout=12)
            if response.status_code == 200:
                data = response.json()
                return True, "Connecté au serveur (appareil : %s)." % data.get("device", "?")
            if response.status_code in (401, 403):
                return False, "Jeton d'appareil invalide ou révoqué."
            return False, "Le serveur a répondu %s." % response.status_code
        except Exception as exc:
            return False, "Connexion impossible : %s" % exc

    # ------------------------------------------------------------------
    # Scan et envoi
    # ------------------------------------------------------------------
    def _state_key(self, path: Path) -> str:
        return str(path.resolve()).lower()

    def _already_synced(self, path: Path, stat: os.stat_result) -> bool:
        record = self.state["files"].get(self._state_key(path))
        if not record:
            return False
        return (
            record.get("size") == stat.st_size
            and abs(float(record.get("mtime", 0)) - stat.st_mtime) < 1
            and record.get("status") in ("done", "duplicate")
        )

    def scan(self) -> list[Path]:
        found: list[Path] = []
        include_subfolders = bool(self.config.get("include_subfolders", True))
        for folder in self.config.get("folders", []):
            root = Path(folder).expanduser()
            if not root.is_dir():
                continue
            iterator = root.rglob("*") if include_subfolders else root.glob("*")
            for path in iterator:
                try:
                    if not path.is_file() or not is_media(path):
                        continue
                    stat = path.stat()
                    if self._already_synced(path, stat):
                        continue
                    found.append(path)
                except OSError:
                    continue
        return found

    @staticmethod
    def sha256_file(path: Path) -> str:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            while True:
                block = handle.read(HASH_CHUNK)
                if not block:
                    break
                digest.update(block)
        return digest.hexdigest()

    def upload_file(self, path: Path) -> str:
        stat = path.stat()
        size = stat.st_size
        if size <= 0:
            return "ignored"
        digest = self.sha256_file(path)
        mime = _guess_mime(path)

        init = self._request(
            "POST",
            "/api/uploads/init",
            json={"filename": path.name, "size": size, "sha256": digest, "mime": mime},
            timeout=30,
        )
        if init.status_code == 413:
            raise RuntimeError(_error_message(init))
        init.raise_for_status()
        session_data = init.json()
        if session_data.get("duplicate"):
            self._mark(path, stat, digest, "duplicate", session_data.get("photo"))
            return "duplicate"

        upload_id = session_data.get("upload_id")
        if not upload_id:
            raise RuntimeError("Le serveur n'a pas créé de session d'envoi.")
        offset = int(session_data.get("received") or 0)
        chunk_size = int(session_data.get("chunk_size") or self.config.get("chunk_size") or CHUNK_SIZE)

        with open(path, "rb") as handle:
            handle.seek(offset)
            while offset < size:
                chunk = handle.read(chunk_size)
                if not chunk:
                    break
                response = self._request(
                    "POST",
                    f"/api/uploads/{upload_id}/chunk",
                    params={"offset": offset},
                    data=chunk,
                    headers={"Content-Type": "application/octet-stream"},
                    timeout=300,
                )
                if response.status_code == 409:
                    detail = response.json().get("detail", {})
                    offset = int(detail.get("received", offset)) if isinstance(detail, dict) else offset
                    handle.seek(offset)
                    continue
                if response.status_code >= 400:
                    raise RuntimeError(_error_message(response))
                offset = int(response.json().get("received", offset + len(chunk)))

        complete = self._request(
            "POST",
            f"/api/uploads/{upload_id}/complete",
            json={"sha256": digest},
            timeout=60,
        )
        if complete.status_code >= 400:
            raise RuntimeError(_error_message(complete))
        result = complete.json()
        self._mark(path, stat, digest, "duplicate" if result.get("duplicate") else "done", result.get("photo"))
        return "duplicate" if result.get("duplicate") else "done"

    def _mark(self, path: Path, stat: os.stat_result, digest: str, status: str, photo=None) -> None:
        with self.lock:
            self.state["files"][self._state_key(path)] = {
                "path": str(path),
                "size": stat.st_size,
                "mtime": stat.st_mtime,
                "sha256": digest,
                "status": status,
                "photo_id": (photo or {}).get("id"),
                "synced_at": time.time(),
            }
            save_json(STATE_FILE, self.state)

    def sync_once(self) -> dict:
        if self.syncing:
            return {"skipped": True}
        with self.lock:
            self.syncing = True
        counts = {"uploaded": 0, "duplicate": 0, "errors": 0, "ignored": 0}
        try:
            if self.paused:
                return {"paused": True}
            ok, message = self.test_connection()
            if not ok:
                self.last_result = message
                self.notify(message)
                return {"error": message}
            files = self.scan()
            if not files:
                self.last_result = "Aucun nouveau fichier."
                return counts
            self.logger.info("%s fichier(s) à envoyer.", len(files))
            for path in files:
                if self.stop_event.is_set():
                    break
                try:
                    outcome = self.upload_file(path)
                    if outcome == "done":
                        counts["uploaded"] += 1
                        self.logger.info("Envoyé : %s", path.name)
                    elif outcome == "duplicate":
                        counts["duplicate"] += 1
                        self.logger.info("Déjà présent : %s", path.name)
                    else:
                        counts["ignored"] += 1
                except Exception as exc:
                    counts["errors"] += 1
                    self.logger.error("Échec pour %s : %s", path.name, exc)
            summary = (
                f"{counts['uploaded']} envoyé(s), {counts['duplicate']} doublon(s), "
                f"{counts['errors']} erreur(s)."
            )
            self.last_result = summary
            if counts["uploaded"] or counts["errors"]:
                self.notify(summary)
            return counts
        finally:
            self.syncing = False

    # ------------------------------------------------------------------
    # Boucle
    # ------------------------------------------------------------------
    def _loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                self.sync_once()
            except Exception as exc:
                self.logger.exception("Erreur de synchronisation : %s", exc)
            interval = max(10, int(self.config.get("interval_seconds", 30)))
            if self.stop_event.wait(interval):
                break

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._loop, name="caudyclood-sync", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=5)


def _guess_mime(path: Path) -> str:
    import mimetypes

    mime, _ = mimetypes.guess_type(str(path))
    return mime or "application/octet-stream"


def _error_message(response) -> str:
    try:
        data = response.json()
    except Exception:
        return f"Erreur HTTP {response.status_code}"
    detail = data.get("detail") if isinstance(data, dict) else None
    if isinstance(detail, str):
        return detail
    if isinstance(detail, dict) and detail.get("message"):
        return detail["message"]
    return f"Erreur HTTP {response.status_code}"


# ----------------------------------------------------------------------
# Interface de configuration (Tkinter)
# ----------------------------------------------------------------------
def settings_dialog() -> int:
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except Exception as exc:
        print("Tkinter indisponible :", exc)
        return 1

    config = load_config()
    root = tk.Tk()
    root.title("CaudyClood - Agent de synchronisation")
    root.geometry("620x560")
    root.minsize(560, 520)

    frame = ttk.Frame(root, padding=16)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(1, weight=1)

    ttk.Label(frame, text="Adresse du serveur").grid(row=0, column=0, sticky="w", pady=6)
    server_var = tk.StringVar(value=config.get("server_url", ""))
    ttk.Entry(frame, textvariable=server_var).grid(row=0, column=1, sticky="ew", pady=6)

    ttk.Label(frame, text="Jeton d'appareil").grid(row=1, column=0, sticky="w", pady=6)
    token_var = tk.StringVar(value=config.get("token", ""))
    ttk.Entry(frame, textvariable=token_var, show="•").grid(row=1, column=1, sticky="ew", pady=6)

    ttk.Label(frame, text="Dossiers à surveiller").grid(row=2, column=0, sticky="nw", pady=6)
    folders_frame = ttk.Frame(frame)
    folders_frame.grid(row=2, column=1, sticky="nsew", pady=6)
    folders_frame.columnconfigure(0, weight=1)
    folders_frame.rowconfigure(0, weight=1)
    folders_text = tk.Text(folders_frame, height=7, wrap="none")
    folders_text.grid(row=0, column=0, sticky="nsew")
    folders_text.insert("1.0", "\n".join(config.get("folders", [])))
    scrollbar = ttk.Scrollbar(folders_frame, orient="vertical", command=folders_text.yview)
    scrollbar.grid(row=0, column=1, sticky="ns")
    folders_text.configure(yscrollcommand=scrollbar.set)

    def browse_folder():
        chosen = filedialog.askdirectory(title="Choisir un dossier à surveiller")
        if chosen:
            current = folders_text.get("1.0", "end").strip()
            folders_text.delete("1.0", "end")
            folders_text.insert("1.0", (current + "\n" + chosen).strip())

    ttk.Button(frame, text="Parcourir…", command=browse_folder).grid(row=3, column=1, sticky="e", pady=(0, 6))

    options = ttk.Frame(frame)
    options.grid(row=4, column=0, columnspan=2, sticky="ew", pady=6)
    interval_var = tk.IntVar(value=int(config.get("interval_seconds", 30)))
    ttk.Label(options, text="Intervalle (secondes)").pack(side="left")
    ttk.Spinbox(options, from_=10, to=3600, textvariable=interval_var, width=7).pack(side="left", padx=(6, 18))
    subfolders_var = tk.BooleanVar(value=bool(config.get("include_subfolders", True)))
    ttk.Checkbutton(options, text="Inclure les sous-dossiers", variable=subfolders_var).pack(side="left", padx=(0, 18))
    verify_var = tk.BooleanVar(value=bool(config.get("verify_tls", False)))
    ttk.Checkbutton(options, text="Vérifier le certificat TLS", variable=verify_var).pack(side="left")

    autostart_var = tk.BooleanVar(value=autostart_enabled())
    ttk.Checkbutton(frame, text="Démarrer avec Windows", variable=autostart_var).grid(
        row=5, column=0, columnspan=2, sticky="w", pady=6
    )

    status_var = tk.StringVar(value="")
    status_label = ttk.Label(frame, textvariable=status_var, foreground="#2563eb", wraplength=560)
    status_label.grid(row=6, column=0, columnspan=2, sticky="w", pady=6)

    def collect() -> dict:
        folders = [
            line.strip()
            for line in folders_text.get("1.0", "end").splitlines()
            if line.strip()
        ]
        new_config = dict(config)
        new_config.update(
            {
                "server_url": normalize_server_url(server_var.get()),
                "token": token_var.get().strip(),
                "folders": folders,
                "interval_seconds": max(10, int(interval_var.get() or 30)),
                "include_subfolders": bool(subfolders_var.get()),
                "verify_tls": bool(verify_var.get()),
            }
        )
        return new_config

    def test_connection():
        candidate = collect()
        agent = SyncAgent(candidate)
        ok, message = agent.test_connection()
        status_var.set(message)
        status_label.configure(foreground="#16a34a" if ok else "#dc2626")

    def save_and_close():
        candidate = collect()
        if not candidate.get("server_url") or not candidate.get("token"):
            messagebox.showerror("Configuration incomplète", "L'adresse du serveur et le jeton sont requis.")
            return
        if not candidate.get("folders"):
            if not messagebox.askyesno(
                "Aucun dossier",
                "Aucun dossier n'est configuré. Enregistrer quand même ?",
            ):
                return
        save_config(candidate)
        set_autostart(bool(autostart_var.get()))
        messagebox.showinfo("CaudyClood", "Configuration enregistrée.")
        root.destroy()

    buttons = ttk.Frame(frame)
    buttons.grid(row=7, column=0, columnspan=2, sticky="e", pady=(12, 0))
    ttk.Button(buttons, text="Tester la connexion", command=test_connection).pack(side="left", padx=6)
    ttk.Button(buttons, text="Annuler", command=root.destroy).pack(side="left", padx=6)
    ttk.Button(buttons, text="Enregistrer", command=save_and_close).pack(side="left", padx=6)

    root.mainloop()
    return 0


# ----------------------------------------------------------------------
# Icône de notification
# ----------------------------------------------------------------------
def tray_image(size: int = 64):
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([2, 2, size - 3, size - 3], radius=size // 5, fill=(37, 99, 235, 255))
    draw.ellipse([size * 0.62, size * 0.14, size * 0.84, size * 0.36], fill=(250, 204, 21, 255))
    draw.rounded_rectangle([size * 0.16, size * 0.48, size * 0.84, size * 0.74], radius=size * 0.12, fill=(255, 255, 255, 255))
    draw.ellipse([size * 0.2, size * 0.34, size * 0.5, size * 0.64], fill=(255, 255, 255, 255))
    draw.ellipse([size * 0.36, size * 0.24, size * 0.68, size * 0.56], fill=(255, 255, 255, 255))
    draw.ellipse([size * 0.52, size * 0.34, size * 0.82, size * 0.64], fill=(255, 255, 255, 255))
    return image


def open_settings_subprocess() -> None:
    if getattr(sys, "frozen", False):
        command = [sys.executable, "--settings"]
    else:
        command = [sys.executable, str(Path(__file__).resolve()), "--settings"]
    subprocess.Popen(command)


def run_tray(agent: SyncAgent) -> int:
    try:
        import pystray
    except Exception as exc:
        print("pystray indisponible (%s). Mode console." % exc)
        return run_console(agent)

    def on_sync(icon, item):
        threading.Thread(target=agent.sync_once, daemon=True).start()

    def on_pause(icon, item):
        agent.toggle_pause()

    def on_open(icon, item):
        folders = agent.config.get("folders") or []
        target = Path(folders[0]) if folders and Path(folders[0]).is_dir() else CONFIG_DIR
        try:
            os.startfile(str(target))  # type: ignore[attr-defined]
        except Exception:
            pass

    def on_settings(icon, item):
        open_settings_subprocess()

    def on_quit(icon, item):
        agent.stop()
        icon.stop()

    def pause_label(item):
        return "Reprendre la synchronisation" if agent.paused else "Mettre en pause"

    def notify(message):
        try:
            icon.notify(message, "CaudyClood")
        except Exception:
            pass

    agent.notify_callback = notify
    menu = pystray.Menu(
        pystray.MenuItem("Synchroniser maintenant", on_sync, default=True),
        pystray.MenuItem(pause_label, on_pause),
        pystray.MenuItem("Ouvrir le dossier", on_open),
        pystray.MenuItem("Paramètres…", on_settings),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quitter", on_quit),
    )
    icon = pystray.Icon("CaudyClood", tray_image(), "CaudyClood - synchronisation", menu)
    agent.start()
    icon.run()
    agent.stop()
    return 0


def run_console(agent: SyncAgent) -> int:
    agent.start()
    try:
        while agent.thread and agent.thread.is_alive():
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        agent.stop()
    return 0


def main(argv: list[str] | None = None) -> int:
    global CONFIG_FILE, STATE_FILE, LOG_FILE

    parser = argparse.ArgumentParser(description="Agent de synchronisation CaudyClood")
    parser.add_argument("--config", default=str(CONFIG_FILE), help="Fichier de configuration")
    parser.add_argument("--settings", action="store_true", help="Ouvrir la fenêtre de configuration")
    parser.add_argument("--no-tray", action="store_true", help="Fonctionner sans icône de notification")
    parser.add_argument("--once", action="store_true", help="Synchroniser une fois puis quitter")
    parser.add_argument("--verbose", action="store_true", help="Journal détaillé")
    args = parser.parse_args(argv)

    CONFIG_FILE = Path(args.config)
    STATE_FILE = CONFIG_FILE.with_name("state.json")
    LOG_FILE = CONFIG_FILE.with_name("agent.log")

    logger = setup_logging(args.verbose)

    if args.settings:
        return settings_dialog()

    config = load_config()
    if not config.get("server_url") or not config.get("token"):
        if args.once or args.no_tray:
            logger.error("Configuration manquante. Lancez l'agent avec --settings.")
            return 2
        return settings_dialog()

    agent = SyncAgent(config)
    if args.once:
        result = agent.sync_once()
        logger.info("Résultat : %s", result)
        return 0 if not result.get("error") else 1
    if args.no_tray:
        return run_console(agent)
    return run_tray(agent)


if __name__ == "__main__":
    raise SystemExit(main())
