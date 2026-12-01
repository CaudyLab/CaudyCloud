"""Contrôle du serveur Uvicorn (démarrage, arrêt, redémarrage)."""

import datetime
import logging
import threading
import time

import uvicorn

from .config import CONFIG
from .services.network import generate_self_signed_cert

logger = logging.getLogger("caudyclood.runtime")
STARTED_AT = datetime.datetime.utcnow()


class ServerController:
    def __init__(self, app):
        self.app = app
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()

    @property
    def running(self) -> bool:
        return bool(self._server and self._thread and self._thread.is_alive() and self._server.started)

    def _build_config(self) -> uvicorn.Config:
        host = CONFIG.get("host", "0.0.0.0")
        port = int(CONFIG.get("port", 8443))
        ssl_certfile = None
        ssl_keyfile = None
        if CONFIG.get("https_enabled", True):
            mode = CONFIG.get("tls_mode", "selfsigned")
            if mode == "custom" and CONFIG.get("cert_file") and CONFIG.get("key_file"):
                ssl_certfile = CONFIG["cert_file"]
                ssl_keyfile = CONFIG["key_file"]
            else:
                ssl_certfile, ssl_keyfile = generate_self_signed_cert()
        return uvicorn.Config(
            self.app,
            host=host,
            port=port,
            log_level="info",
            ssl_certfile=ssl_certfile,
            ssl_keyfile=ssl_keyfile,
            lifespan="on",
            timeout_keep_alive=30,
        )

    def start(self) -> bool:
        with self._lock:
            if self.running:
                return True
            try:
                config = self._build_config()
            except Exception as exc:
                logger.error("Configuration du serveur impossible : %s", exc)
                return False
            server = uvicorn.Server(config)
            thread = threading.Thread(target=server.run, name="caudyclood-uvicorn", daemon=True)
            self._server = server
            self._thread = thread
            thread.start()
            for _ in range(100):
                if server.started:
                    logger.info(
                        "Serveur démarré sur %s:%s (%s)",
                        CONFIG.get("host"),
                        CONFIG.get("port"),
                        "HTTPS" if CONFIG.get("https_enabled") else "HTTP",
                    )
                    return True
                if not thread.is_alive():
                    break
                time.sleep(0.1)
            logger.error("Le serveur n'a pas démarré (port occupé ou certificat invalide ?).")
            return False

    def stop(self) -> None:
        with self._lock:
            server = self._server
            thread = self._thread
            if server:
                server.should_exit = True
            if thread and thread.is_alive():
                thread.join(timeout=12)
            self._server = None
            self._thread = None
            logger.info("Serveur arrêté.")

    def restart(self) -> bool:
        with self._lock:
            logger.info("Redémarrage du serveur…")
            self.stop()
            time.sleep(0.4)
            return self.start()


SERVER_CONTROLLER: ServerController | None = None


def set_controller(controller: ServerController | None) -> None:
    global SERVER_CONTROLLER
    SERVER_CONTROLLER = controller


def uptime_seconds() -> int:
    return int((datetime.datetime.utcnow() - STARTED_AT).total_seconds())