"""Test de fumée de bout en bout du serveur CaudyClood.

Démarre le vrai serveur (Uvicorn) dans un répertoire de données temporaire,
puis vérifie HTTP et HTTPS : santé, connexion, appairage d'un appareil, envoi
par morceaux, doublon, galerie, pages web et PWA.

Usage :
    python scripts/smoke_test.py
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests
import urllib3
from PIL import Image

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ROOT = Path(__file__).resolve().parent.parent
ADMIN = {"username": "admin", "password": "admin"}


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def make_jpeg(color="navy", size=(48, 32), exif_date=None) -> bytes:
    image = Image.new("RGB", size, color=color)
    buffer = io.BytesIO()
    options = {}
    if exif_date:
        exif = Image.Exif()
        exif[36867] = exif_date
        exif[306] = exif_date
        options["exif"] = exif.tobytes()
    image.save(buffer, format="JPEG", **options)
    return buffer.getvalue()


class Server:
    def __init__(self, https: bool):
        self.https = https
        self.data_dir = Path(tempfile.mkdtemp(prefix="caudyclood-smoke-"))
        self.port = free_port()
        self.process: subprocess.Popen | None = None
        self.log_path = self.data_dir / "server.log"
        self.scheme = "https" if https else "http"
        self.base = f"{self.scheme}://127.0.0.1:{self.port}"

    def write_config(self) -> None:
        config = {
            "server_name": "CaudyClood Smoke",
            "host": "127.0.0.1",
            "port": self.port,
            "root_dir": str(self.data_dir / "photos"),
            "quota_per_device_gb": 0,
            "https_enabled": self.https,
            "tls_mode": "selfsigned",
            "cert_file": "",
            "key_file": "",
            "upnp_enabled": False,
            "upnp_external_port": 0,
            "cloudflare_enabled": False,
            "auto_open_browser": False,
            "first_run": False,
            "admin_username": "admin",
        }
        (self.data_dir / "config.json").write_text(
            json.dumps(config, indent=2), encoding="utf-8"
        )

    def start(self) -> None:
        self.write_config()
        env = dict(os.environ)
        env["CAUDYCLOUD_DATA"] = str(self.data_dir)
        env["CAUDYCLOUD_ADMIN_PASSWORD"] = "admin"
        env["PYTHONUNBUFFERED"] = "1"
        env.pop("CAUDYCLOUD_TESTING", None)
        log = self.log_path.open("w", encoding="utf-8")
        self.process = subprocess.Popen(
            [sys.executable, "-m", "app.main", "--no-tray"],
            cwd=str(ROOT),
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 90
        while time.time() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(
                    "Le serveur s'est arrêté au démarrage.\n"
                    + self.log_path.read_text(encoding="utf-8", errors="replace")
                )
            try:
                response = requests.get(self.base + "/api/health", timeout=2, verify=False)
                if response.status_code == 200:
                    return
            except requests.RequestException:
                pass
            time.sleep(0.5)
        raise RuntimeError(
            "Le serveur n'a pas répondu dans le délai imparti.\n"
            + self.log_path.read_text(encoding="utf-8", errors="replace")
        )

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=10)


class Checks:
    def __init__(self):
        self.count = 0

    def ok(self, label: str) -> None:
        self.count += 1
        print(f"  [OK] {label}")

    def equal(self, label: str, actual, expected) -> None:
        assert actual == expected, f"{label} : attendu {expected!r}, obtenu {actual!r}"
        self.ok(label)

    def true(self, label: str, value) -> None:
        assert value, f"{label} : valeur fausse ({value!r})"
        self.ok(label)


def run_flow(https: bool) -> None:
    label = "HTTPS" if https else "HTTP"
    print(f"\n=== Serveur {label} ===")
    server = Server(https)
    checks = Checks()
    failed = True
    try:
        server.start()
        checks.ok(f"Serveur démarré sur {server.base}")

        health = requests.get(server.base + "/api/health", timeout=10, verify=False).json()
        checks.true("Santé OK", health.get("ok") is True)
        checks.equal("Nom du serveur", health.get("name"), "CaudyClood Smoke")
        checks.equal("Mode HTTPS annoncé", health.get("https"), https)

        session = requests.Session()
        session.verify = False
        login = session.post(server.base + "/api/auth/login", json=ADMIN, timeout=10)
        checks.equal("Connexion administrateur", login.status_code, 200)
        checks.equal("Utilisateur connecté", login.json().get("username"), "admin")

        me = session.get(server.base + "/api/auth/me", timeout=10)
        checks.equal("Session /me", me.status_code, 200)

        created = session.post(
            server.base + "/api/devices",
            json={"name": "Téléphone Smoke", "platform": "phone"},
            timeout=10,
        )
        checks.equal("Création d'un appareil", created.status_code, 201)
        device = created.json()
        token = device["token"]
        checks.true("Jeton d'appareil fourni", len(token) >= 32)
        checks.true("QR code d'appairage fourni", device["qr_data_url"].startswith("data:image/png;base64,"))
        checks.true("URL d'appairage avec fragment", "#pair=" in device["pairing_url"])

        headers = {"Authorization": "Bearer " + token}
        ping = requests.get(server.base + "/api/device/ping", headers=headers, timeout=10, verify=False)
        checks.equal("Ping de l'appareil", ping.status_code, 200)

        data = make_jpeg(color="teal", size=(64, 48), exif_date="2021:07:14 10:30:00")
        digest = hashlib.sha256(data).hexdigest()
        init = requests.post(
            server.base + "/api/uploads/init",
            headers=headers,
            json={"filename": "vacances.jpg", "size": len(data), "sha256": digest, "mime": "image/jpeg"},
            timeout=10,
            verify=False,
        )
        checks.equal("Initialisation de l'envoi", init.status_code, 200)
        upload_id = init.json()["upload_id"]
        checks.true("Identifiant d'envoi créé", bool(upload_id))

        chunk = requests.post(
            server.base + f"/api/uploads/{upload_id}/chunk?offset=0",
            headers={**headers, "Content-Type": "application/octet-stream"},
            data=data,
            timeout=30,
            verify=False,
        )
        checks.equal("Envoi du morceau", chunk.status_code, 200)
        checks.equal("Octets reçus", chunk.json()["received"], len(data))

        complete = requests.post(
            server.base + f"/api/uploads/{upload_id}/complete",
            headers=headers,
            json={"sha256": digest},
            timeout=30,
            verify=False,
        )
        checks.equal("Finalisation de l'envoi", complete.status_code, 200)
        photo = complete.json()["photo"]
        checks.equal("Photo non doublon", complete.json()["duplicate"], False)
        checks.equal("Date EXIF conservée", photo["taken_at"][:10], "2021-07-14")
        checks.equal("Heure EXIF conservée telle quelle", photo["taken_at"], "2021-07-14T10:30:00")
        checks.true("Date d'envoi marquée UTC", photo["uploaded_at"].endswith("Z"))
        checks.true("Miniature générée", bool(photo.get("thumb_url")))

        duplicate = requests.post(
            server.base + "/api/uploads/init",
            headers=headers,
            json={"filename": "vacances.jpg", "size": len(data), "sha256": digest, "mime": "image/jpeg"},
            timeout=10,
            verify=False,
        )
        checks.equal("Doublon détecté", duplicate.json()["duplicate"], True)
        checks.equal("Même photo renvoyée", duplicate.json()["photo"]["id"], photo["id"])

        stored = Path(server.data_dir) / "photos" / device["folder"] / "2021" / "07"
        files = list(stored.glob("*.jpg"))
        checks.equal("Fichier rangé dans <appareil>/<année>/<mois>", len(files), 1)
        checks.true("Contenu identique", files[0].read_bytes() == data)

        gallery = session.get(server.base + "/api/photos", timeout=10)
        checks.equal("Galerie accessible", gallery.status_code, 200)
        checks.equal("Photo présente dans la galerie", gallery.json()["total"], 1)

        thumb = session.get(server.base + photo["thumb_url"], timeout=10)
        checks.equal("Miniature téléchargeable", thumb.status_code, 200)
        checks.true("Miniature JPEG", thumb.headers["content-type"].startswith("image/jpeg"))

        file_response = session.get(server.base + photo["file_url"], timeout=10)
        checks.equal("Fichier original téléchargeable", file_response.status_code, 200)
        checks.equal("Intégrité du fichier servi", file_response.content, data)

        dashboard = session.get(server.base + "/api/dashboard", timeout=10)
        checks.equal("Tableau de bord", dashboard.status_code, 200)
        checks.equal("Compteur de photos", dashboard.json()["counts"]["photos"], 1)

        for path in ("/login", "/", "/gallery", "/settings"):
            page = session.get(server.base + path, timeout=10)
            checks.equal(f"Page {path}", page.status_code, 200)
            checks.true(f"Page {path} en français", "CaudyClood" in page.text)

        pwa = requests.get(server.base + "/pwa/", timeout=10, verify=False)
        checks.equal("PWA servie", pwa.status_code, 200)
        manifest = requests.get(server.base + "/pwa/manifest.json", timeout=10, verify=False)
        checks.equal("Manifeste PWA", manifest.status_code, 200)
        checks.equal("Nom court du manifeste", manifest.json()["short_name"], "CaudyClood")

        revoked = session.post(server.base + f"/api/devices/{device['id']}/revoke", timeout=10)
        checks.equal("Révocation de l'appareil", revoked.status_code, 200)
        after = requests.get(server.base + "/api/device/ping", headers=headers, timeout=10, verify=False)
        checks.equal("Jeton révoqué refusé", after.status_code, 401)

        print(f"  {checks.count} vérifications réussies en {label}.")
        failed = False
    finally:
        server.stop()
        if failed:
            print("  Journal du serveur :")
            print(server.log_path.read_text(encoding="utf-8", errors="replace")[-3000:])


def main() -> int:
    try:
        run_flow(https=False)
        run_flow(https=True)
    except Exception as exc:  # noqa: BLE001
        print(f"\nÉCHEC : {exc}")
        return 1
    print("\nTest de fumée réussi (HTTP et HTTPS).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
