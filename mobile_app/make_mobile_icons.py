"""Génère les icônes Android/iOS du client Flutter à partir du logo CaudyClood.

Usage :
    & ..\\.venv\\Scripts\\python.exe make_mobile_icons.py
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
FLUTTER = ROOT / "flutter_client"

BLUE = (37, 99, 235)
VIOLET = (124, 58, 237)
YELLOW = (250, 204, 21)
WHITE = (255, 255, 255)


def lerp(a: int, b: int, t: float) -> int:
    return int(round(a + (b - a) * t))


def make_icon(size: int) -> Image.Image:
    render = max(1024, size * 4)
    image = Image.new("RGB", (render, render))
    draw = ImageDraw.Draw(image)
    for y in range(render):
        t = y / max(1, render - 1)
        draw.line(
            [(0, y), (render, y)],
            fill=(
                lerp(BLUE[0], VIOLET[0], t),
                lerp(BLUE[1], VIOLET[1], t),
                lerp(BLUE[2], VIOLET[2], t),
            ),
        )

    side = render * 0.78
    offset = (render - side) / 2

    def box(x0: float, y0: float, x1: float, y1: float) -> list[float]:
        return [
            offset + side * x0,
            offset + side * y0,
            offset + side * x1,
            offset + side * y1,
        ]

    draw.ellipse(box(0.63, 0.13, 0.87, 0.37), fill=YELLOW)
    draw.rounded_rectangle(box(0.16, 0.46, 0.84, 0.74), radius=side * 0.14, fill=WHITE)
    draw.ellipse(box(0.20, 0.34, 0.50, 0.64), fill=WHITE)
    draw.ellipse(box(0.36, 0.22, 0.68, 0.54), fill=WHITE)
    draw.ellipse(box(0.52, 0.32, 0.82, 0.62), fill=WHITE)

    return image.resize((size, size), Image.Resampling.LANCZOS).convert("RGBA")


def android_icons() -> None:
    sizes = {
        "mdpi": 48,
        "hdpi": 72,
        "xhdpi": 96,
        "xxhdpi": 144,
        "xxxhdpi": 192,
    }
    for density, size in sizes.items():
        target = FLUTTER / "android" / "app" / "src" / "main" / "res" / f"mipmap-{density}" / "ic_launcher.png"
        make_icon(size).save(target)
        print(f"Android {density}: {size}x{size}")


def ios_icons() -> None:
    contents_path = (
        FLUTTER / "ios" / "Runner" / "Assets.xcassets" / "AppIcon.appiconset" / "Contents.json"
    )
    contents = json.loads(contents_path.read_text(encoding="utf-8"))
    scales = {"1x": 1, "2x": 2, "3x": 3}
    for entry in contents["images"]:
        filename = entry["filename"]
        base = float(entry["size"].split("x")[0])
        factor = scales[entry["scale"]]
        size = int(round(base * factor))
        make_icon(size).save(contents_path.parent / filename)
        print(f"iOS {filename}: {size}x{size}")


if __name__ == "__main__":
    android_icons()
    ios_icons()
    print("Icônes générées.")
