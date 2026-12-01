"""Génère les icônes CaudyClood (PWA, favicon, installateur Windows).

Usage : python scripts/make_icons.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
PWA_ICONS = ROOT / "pwa" / "icons"
ADMIN_ICONS = ROOT / "app" / "static" / "icons"
INSTALLER = ROOT / "installer"

BLUE = (37, 99, 235)
VIOLET = (124, 58, 237)
YELLOW = (250, 204, 21)
WHITE = (255, 255, 255)


def lerp(a: int, b: int, t: float) -> int:
    return int(round(a + (b - a) * t))


def gradient(size: int) -> Image.Image:
    image = Image.new("RGB", (size, size))
    draw = ImageDraw.Draw(image)
    for y in range(size):
        t = y / max(1, size - 1)
        color = (lerp(BLUE[0], VIOLET[0], t), lerp(BLUE[1], VIOLET[1], t), lerp(BLUE[2], VIOLET[2], t))
        draw.line([(0, y), (size, y)], fill=color)
    return image


def draw_mark(image: Image.Image, scale: float = 0.78) -> None:
    """Dessine le nuage blanc et le soleil jaune au centre de l'image."""
    size = image.size[0]
    draw = ImageDraw.Draw(image)
    side = size * scale
    offset = (size - side) / 2

    def box(x0: float, y0: float, x1: float, y1: float):
        return [
            offset + side * x0,
            offset + side * y0,
            offset + side * x1,
            offset + side * y1,
        ]

    # Soleil
    draw.ellipse(box(0.63, 0.13, 0.87, 0.37), fill=YELLOW)

    # Nuage : corps arrondi + trois bosses
    draw.rounded_rectangle(box(0.16, 0.46, 0.84, 0.74), radius=side * 0.14, fill=WHITE)
    draw.ellipse(box(0.20, 0.34, 0.50, 0.64), fill=WHITE)
    draw.ellipse(box(0.36, 0.22, 0.68, 0.54), fill=WHITE)
    draw.ellipse(box(0.52, 0.32, 0.82, 0.62), fill=WHITE)


def rounded_mask(size: int, radius_ratio: float = 0.22) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * radius_ratio), fill=255)
    return mask


def make_icon(size: int, scale: float = 0.78, rounded: bool = False) -> Image.Image:
    render = max(1024, size * 4)
    image = gradient(render)
    draw_mark(image, scale)
    image = image.resize((size, size), Image.Resampling.LANCZOS)
    if rounded:
        output = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        output.paste(image, (0, 0), rounded_mask(size))
        return output
    return image.convert("RGBA")


def save_png(image: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)
    print(f"  {path.relative_to(ROOT)}")


def main() -> None:
    print("Génération des icônes CaudyClood…")
    PWA_ICONS.mkdir(parents=True, exist_ok=True)
    ADMIN_ICONS.mkdir(parents=True, exist_ok=True)
    INSTALLER.mkdir(parents=True, exist_ok=True)

    icon_512 = make_icon(512)
    icon_192 = make_icon(192)
    maskable = make_icon(512, scale=0.58)
    apple = make_icon(180)
    rounded_512 = make_icon(512, rounded=True)

    save_png(icon_512, PWA_ICONS / "icon-512.png")
    save_png(icon_192, PWA_ICONS / "icon-192.png")
    save_png(maskable, PWA_ICONS / "maskable-512.png")
    save_png(apple, PWA_ICONS / "apple-touch-icon.png")
    save_png(rounded_512, PWA_ICONS / "icon-rounded-512.png")

    save_png(icon_512, ADMIN_ICONS / "icon-512.png")
    save_png(icon_192, ADMIN_ICONS / "icon-192.png")

    ico_source = make_icon(256)
    ico_path = ADMIN_ICONS / "favicon.ico"
    ico_source.save(ico_path, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"  {ico_path.relative_to(ROOT)}")

    installer_ico = INSTALLER / "caudyclood.ico"
    installer_ico.write_bytes(ico_path.read_bytes())
    print(f"  {installer_ico.relative_to(ROOT)}")

    print("Terminé.")


if __name__ == "__main__":
    main()
