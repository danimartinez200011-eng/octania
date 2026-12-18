"""Genera los iconos PNG de la app instalable a partir del diseño del SVG.

Uso:
    python -m scripts.make_icons

Crea en `app/static/` los iconos 192, 512, el maskable 512 y el de iOS (180).
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
BG = "#1a1712"
PAPER = "#f2ebdd"
OXIDE = "#b0472c"


def _icon(size: int, maskable: bool = False) -> Image.Image:
    """Dibuja el icono a 4x y lo reduce para que los bordes salgan suaves."""
    k = size / 512.0
    big = 512 * 4
    s = big / 512.0
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if maskable:
        d.rectangle([0, 0, big, big], fill=BG)
        r, w = 128, 30
    else:
        d.rounded_rectangle([0, 0, big - 1, big - 1], radius=96 * s, fill=BG)
        r, w = 150, 34
    c = big / 2
    d.ellipse([c - r * s, c - r * s, c + r * s, c + r * s],
              outline=PAPER, width=max(1, int(w * s)))
    dot = 62 if not maskable else 52
    d.ellipse([c - dot * s, c - dot * s, c + dot * s, c + dot * s], fill=OXIDE)
    y0, y1 = (106, 192) if not maskable else (128, 200)
    half = (34 if not maskable else 30) / 2
    d.rounded_rectangle([c - half * s, y0 * s, c + half * s, y1 * s],
                        radius=half * s, fill=PAPER)
    out = img.resize((int(round(512 * k)), int(round(512 * k))), Image.LANCZOS)
    return out


def main() -> None:
    targets = [
        ("icon-192.png", 192, False),
        ("icon-512.png", 512, False),
        ("icon-maskable-512.png", 512, True),
        ("apple-touch-icon.png", 180, False),
    ]
    for name, size, maskable in targets:
        _icon(size, maskable).save(STATIC / name, format="PNG", optimize=True)
        print("escrito", STATIC / name)


if __name__ == "__main__":
    main()
