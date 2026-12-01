"""Point d'entrée CaudyClood : application FastAPI + serveur + systray."""

import argparse
import asyncio
import datetime
import logging
import os
import sys
import time
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from . import runtime
from .auth import user_from_request
from .config import CERT_DIR, CONFIG, DATA_DIR
from .database import SessionLocal, get_db, init_db
from .routers import (
    auth_router,
    dashboard,
    device_api,
    devices,
    photos,
    settings,
    uploads,
    users,
)
from .services.events import log_event
from .services.network import (
    cloudflare_status,
    generate_self_signed_cert,
    get_local_ip,
    server_urls,
    start_cloudflare,
    start_upnp,
    stop_cloudflare,
    stop_upnp,
    upnp_status,
)
from .services.storage import cleanup_old_uploads

TESTING = os.getenv("CAUDYCLOUD_TESTING") == "1"

PROJECT_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
STATIC_DIR = PROJECT_ROOT / "app" / "static"
TEMPLATES_DIR = PROJECT_ROOT / "app" / "templates"
PWA_DIR = PROJECT_ROOT / "pwa"

logger = logging.getLogger("caudyclood")


def _ensure_std_streams() -> None:
    """En mode fenêtré (exécutable PyInstaller), sys.stdout/stderr valent None.

    Uvicorn configure ses formateurs via logging.config et échoue si les flux
    sont absents. On les redirige vers le vide : les journaux utiles vont dans
    le fichier caudyclood.log.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return
    stream = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def setup_logging() -> None:
    _ensure_std_streams()
    if logging.getLogger("caudyclood").handlers:
        return
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    file_handler = RotatingFileHandler(
        DATA_DIR / "caudyclood.log", maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    if not getattr(sys, "frozen", False) and sys.stderr is not None:
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        logger.addHandler(console)
    logging.getLogger("uvicorn.error").setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        removed = cleanup_old_uploads(db)
        if removed:
            logger.info("%s envoi(s) incomplet(s) nettoyé(s).", removed)
        log_event(db, "Serveur CaudyClood démarré", category="system")
    finally:
        db.close()
    if CONFIG.get("https_enabled", True) and CONFIG.get("tls_mode", "selfsigned") == "selfsigned":
        try:
            generate_self_signed_cert()
        except Exception as exc:
            logger.error("Certificat auto-signé : %s", exc)
    if not TESTING:
        start_upnp()
        start_cloudflare()
    yield
    if not TESTING:
        stop_cloudflare()
        stop_upnp()
    logger.info("Serveur arrêté.")


def create_app() -> FastAPI:
    setup_logging()
    init_db()
    app = FastAPI(
        title="CaudyClood",
        description="Synchronisation de photos auto-hébergée",
        version=CONFIG.get("version", "1.0.0"),
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    app.include_router(auth_router.router)
    app.include_router(users.router)
    app.include_router(devices.router)
    app.include_router(uploads.router)
    app.include_router(photos.router)
    app.include_router(settings.router)
    app.include_router(device_api.router)
    app.include_router(dashboard.router)

    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    if PWA_DIR.exists():
        app.mount("/pwa", StaticFiles(directory=str(PWA_DIR), html=True), name="pwa")
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    def page_context(request: Request, user, page: str) -> dict:
        return {
            "request": request,
            "user": user,
            "page": page,
            "server_name": CONFIG.get("server_name", "CaudyClood"),
            "version": CONFIG.get("version", "1.0.0"),
            "is_admin": bool(user and user.is_admin),
            "pwa_url": "/pwa/",
            "server_urls": server_urls(),
            "https": bool(CONFIG.get("https_enabled", True)),
        }

    def web_user(request: Request, db: Session):
        return user_from_request(request, db)

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request, db: Session = Depends(get_db)):
        user = web_user(request, db)
        if user:
            return RedirectResponse("/", status_code=303)
        return templates.TemplateResponse(request, "login.html", page_context(request, None, "login"))

    @app.get("/", response_class=HTMLResponse)
    def dashboard_page(request: Request, db: Session = Depends(get_db)):
        user = web_user(request, db)
        if not user:
            return RedirectResponse("/login", status_code=303)
        return templates.TemplateResponse(request, "dashboard.html", page_context(request, user, "dashboard"))

    @app.get("/gallery", response_class=HTMLResponse)
    def gallery_page(request: Request, db: Session = Depends(get_db)):
        user = web_user(request, db)
        if not user:
            return RedirectResponse("/login", status_code=303)
        return templates.TemplateResponse(request, "gallery.html", page_context(request, user, "gallery"))

    @app.get("/settings", response_class=HTMLResponse)
    def settings_page(request: Request, db: Session = Depends(get_db)):
        user = web_user(request, db)
        if not user:
            return RedirectResponse("/login", status_code=303)
        if not user.is_admin:
            return RedirectResponse("/", status_code=303)
        return templates.TemplateResponse(request, "settings.html", page_context(request, user, "settings"))

    @app.get("/pwa")
    def pwa_redirect():
        return RedirectResponse("/pwa/", status_code=307)

    @app.get("/health")
    @app.get("/api/health")
    def health():
        return {
            "ok": True,
            "name": CONFIG.get("server_name"),
            "version": CONFIG.get("version"),
            "https": CONFIG.get("https_enabled"),
            "time": datetime.datetime.utcnow().isoformat() + "Z",
            "urls": server_urls(),
        }

    @app.get("/favicon.ico")
    def favicon():
        for candidate in (STATIC_DIR / "icons" / "favicon.ico", STATIC_DIR / "icons" / "icon-192.png"):
            if candidate.exists():
                return FileResponse(candidate)
        return JSONResponse({"detail": "not found"}, status_code=404)

    return app


def _wait_forever(controller) -> None:
    try:
        while True:
            time.sleep(1)
            if not controller.running:
                logger.warning("Le serveur s'est arrêté.")
                break
    except KeyboardInterrupt:
        pass
    finally:
        controller.stop()
        stop_cloudflare()
        stop_upnp()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CaudyClood - serveur de synchronisation de photos")
    parser.add_argument("--no-tray", action="store_true", help="Lancer sans icône dans la zone de notification")
    parser.add_argument("--host", default=None, help="Adresse d'écoute (défaut : configuration)")
    parser.add_argument("--port", type=int, default=None, help="Port d'écoute (défaut : configuration)")
    parser.add_argument("--open-browser", action="store_true", help="Ouvrir l'interface au démarrage")
    args = parser.parse_args(argv)

    setup_logging()
    if args.host:
        CONFIG["host"] = args.host
    if args.port:
        CONFIG["port"] = args.port

    first_run = bool(CONFIG.get("first_run", True))
    init_db()
    app = create_app()
    controller = runtime.ServerController(app)
    runtime.set_controller(controller)

    if not controller.start():
        logger.error("Impossible de démarrer le serveur. Vérifiez le port et les certificats.")
        return 1

    if first_run:
        logger.warning("=" * 60)
        logger.warning("Première utilisation : compte administrateur « admin » / mot de passe « admin »")
        logger.warning("Changez ce mot de passe dans Paramètres > Sécurité dès maintenant.")
        logger.warning("=" * 60)

    url = server_urls()["local"]
    logger.info("Interface web : %s", url)
    logger.info("PWA mobile    : %s/pwa/", server_urls()["lan"])

    if args.open_browser or CONFIG.get("auto_open_browser"):
        import webbrowser
        try:
            webbrowser.open(url)
        except Exception:
            pass

    if args.no_tray:
        _wait_forever(controller)
        return 0

    try:
        from .tray import run_tray
        run_tray(controller)
    except Exception as exc:
        logger.warning("Systray indisponible (%s). Mode console.", exc)
        _wait_forever(controller)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())