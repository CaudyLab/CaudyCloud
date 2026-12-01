"""Icône systray Windows pour le serveur CaudyClood."""

import logging
import os
import webbrowser
from pathlib import Path

from PIL import Image, ImageDraw

from .config import CONFIG, DATA_DIR
from .services.network import server_urls, stop_cloudflare, stop_upnp

logger = logging.getLogger("caudyclood.tray")

STATIC_ICON = Path(__file__).resolve().parent / "static" / "icons" / "icon-192.png"


def _icon_image(size: int = 64) -> Image.Image:
    if STATIC_ICON.exists():
        try:
            return Image.open(STATIC_ICON).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
        except Exception:
            pass
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((2, 2, size - 3, size - 3), radius=14, fill=(37, 99, 235, 255))
    draw.ellipse((14, 18, 34, 38), fill=(255, 255, 255, 235))
    draw.ellipse((26, 26, 50, 50), fill=(255, 255, 255, 235))
    draw.rectangle((20, 40, 46, 48), fill=(255, 255, 255, 235))
    draw.ellipse((38, 16, 48, 26), fill=(250, 204, 21, 255))
    return img


def run_tray(controller) -> None:
    import pystray

    def open_interface(_icon=None, _item=None):
        try:
            webbrowser.open(server_urls()["local"])
        except Exception as exc:
            logger.warning("Ouverture du navigateur impossible : %s", exc)

    def open_data(_icon=None, _item=None):
        try:
            os.startfile(str(DATA_DIR))  # type: ignore[attr-defined]
        except Exception:
            webbrowser.open(DATA_DIR.as_uri())

    def toggle_server(icon=None, _item=None):
        if controller.running:
            controller.stop()
        else:
            controller.start()
        if icon:
            icon.update_menu()

    def restart(icon=None, _item=None):
        controller.restart()
        if icon:
            icon.update_menu()

    def quit_app(icon, _item=None):
        logger.info("Arrêt demandé depuis le systray.")
        controller.stop()
        stop_cloudflare()
        stop_upnp()
        icon.stop()

    def status_text(_item=None):
        if controller.running:
            scheme = "https" if CONFIG.get("https_enabled") else "http"
            return f"Serveur actif — {scheme}://{server_urls()['lan'].split('://', 1)[1]}"
        return "Serveur arrêté"

    def server_label(_item=None):
        return "Arrêter le serveur" if controller.running else "Démarrer le serveur"

    menu = pystray.Menu(
        pystray.MenuItem("Ouvrir l'interface", open_interface, default=True),
        pystray.MenuItem(status_text, None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(server_label, toggle_server),
        pystray.MenuItem("Redémarrer", restart),
        pystray.MenuItem("Ouvrir le dossier de données", open_data),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quitter CaudyClood", quit_app),
    )
    icon = pystray.Icon(
        "caudyclood",
        _icon_image(),
        f"{CONFIG.get('server_name', 'CaudyClood')} — synchronisation de photos",
        menu,
    )
    logger.info("Icône systray démarrée.")
    icon.run()