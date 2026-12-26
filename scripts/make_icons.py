"""Genera los iconos PNG de la app instalable a partir de la marca de Oraculitro.

Uso:
    python -m scripts.make_icons

Crea en `app/static/` los iconos 192, 512, el maskable 512 y el de iOS (180).
La marca es una «O» de aguja (medidor de octanaje) y una chispa de cuatro
puntas que sale por la abertura: el precio y la inteligencia que lo anticipa.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
BG_TOP = (24, 54, 43)
BG_BOTTOM = (9, 22, 18)
PAPER = (245, 241, 230, 255)
LIME = (217, 255, 59, 255)
AMBER = (255, 181, 46, 255)
CREAM_SOFT = (245, 241, 230, 235)


def _gradient(size: int) -> Image.Image:
    img = Image.new("RGB", (size, size))
    px = img.load()
    for y in range(size):
        t = y / max(1, size - 1)
        col = tuple(round(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * t) for i in range(3))
        for x in range(size):
            px[x, y] = col
    return img.convert("RGBA")


def _star(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, k: float,
          fill: tuple[int, ...]) -> None:
    """Estrella de cuatro puntas con lados cóncavos."""
    pts = [
        (cx, cy - r), (cx + k, cy - k), (cx + r, cy), (cx + k, cy + k),
        (cx, cy + r), (cx - k, cy + k), (cx - r, cy), (cx - k, cy - k),
    ]
    d.polygon(pts, fill=fill)


def _icon(size: int, maskable: bool = False) -> Image.Image:
    """Dibuja el icono a 4x y lo reduce para que los bordes salgan suaves."""
    big = 512 * 4
    u = big / 512.0
    base = _gradient(big)

    if not maskable:
        mask = Image.new("L", (big, big), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, big - 1, big - 1], radius=120 * u, fill=255)
        img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        img.paste(base, (0, 0), mask)
    else:
        img = base

    layer = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    def X(v: float) -> float:
        if maskable:
            return (256 + (v - 256) * 0.82) * u
        return v * u

    def S(v: float) -> float:
        return v * u * (0.82 if maskable else 1.0)

    # Aro de la «O» con abertura arriba a la derecha.
    cx, cy, r, w = X(244), X(276), S(112), S(54)
    box = [cx - r, cy - r, cx + r, cy + r]
    d.arc(box, start=29, end=334, fill=PAPER, width=max(1, round(w)))

    # Aguja que sale por la abertura hacia la chispa.
    d.line([X(252), X(268), X(344), X(176)], fill=LIME, width=max(1, round(S(26))))
    for px, py in ((X(252), X(268)), (X(344), X(176))):
        rr = S(13)
        d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=LIME)

    # Pivote.
    hub = S(20)
    hx, hy = X(244), X(276)
    d.ellipse([hx - hub, hy - hub, hx + hub, hy + hub], fill=PAPER)

    # Chispa exterior y su núcleo.
    _star(d, X(388), X(130), S(62), S(7), AMBER)
    _star(d, X(388), X(130), S(30), S(3.2), CREAM_SOFT)
    dx, dy, dr = X(438), X(84), S(9)
    d.ellipse([dx - dr, dy - dr, dx + dr, dy + dr], fill=AMBER)

    if not maskable:
        ring = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        ImageDraw.Draw(ring).rounded_rectangle(
            [16 * u, 16 * u, big - 16 * u, big - 16 * u],
            radius=106 * u, outline=(255, 255, 255, 20), width=max(1, round(2 * u)))
        layer = Image.alpha_composite(layer, ring)

    img = Image.alpha_composite(img, layer)
    target = int(round(512 * size / 512.0))
    return img.resize((target, target), Image.LANCZOS)


def main() -> None:
    targets = [
        ("icon-192.png", 192, False),
        ("icon-512.png", 512, False),
        ("icon-maskable-512.png", 512, True),
        ("apple-touch-icon.png", 180, False),
        # Favicon para buscadores (Google pide PNG cuadrado, múltiplo de 48 px)
        ("favicon-48.png", 48, False),
        ("favicon-96.png", 96, False),
        ("favicon-144.png", 144, False),
    ]
    for name, size, maskable in targets:
        _icon(size, maskable).save(STATIC / name, format="PNG", optimize=True)
        print("escrito", STATIC / name)
    # favicon.ico multi-tamaño (16, 32, 48) en la raíz del sitio
    ico = _icon(48, False)
    ico.save(STATIC / "favicon.ico", format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])
    print("escrito", STATIC / "favicon.ico")


if __name__ == "__main__":
    main()
