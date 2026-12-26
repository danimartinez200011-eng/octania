"""Genera el logotipo completo de Oraculitro en SVG (emblema + nombre en trazados).

Uso (solo hace falta al cambiar la marca):
    pip install fonttools brotli
    python -m scripts.make_logo

Toma las fuentes autoalojadas de `app/static/fonts/`, convierte el texto a
trazados para que el SVG se vea igual en cualquier sitio y escribe
`app/static/logo-oraculitro.svg`. No es necesario para servir la app.
"""
from __future__ import annotations

from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
FONTS = STATIC / "fonts"
OUT = STATIC / "logo-oraculitro.svg"

INK = "#11241D"
LIME = "#D8FF3E"
PAPER = "#F5F1E6"


def _font(name: str, axes: dict | None = None) -> TTFont:
    font = TTFont(FONTS / name)
    if axes and "fvar" in font:
        font = instantiateVariableFont(font, axes)
    return font


def _text_path(font: TTFont, text: str, size: float, tracking: float = 0.0) -> tuple[str, float]:
    """Devuelve el trazado SVG del texto y el ancho total, con línea base en y=0."""
    upm = font["head"].unitsPerEm
    scale = size / upm
    cmap = font.getBestCmap()
    glyphs = font.getGlyphSet()
    x = 0.0
    parts: list[str] = []
    for ch in text:
        gname = cmap.get(ord(ch))
        if not gname:
            continue
        glyph = glyphs[gname]
        pen = SVGPathPen(glyphs)
        glyph.draw(TransformPen(pen, (scale, 0, 0, -scale, x, 0)))
        d = pen.getCommands()
        if d:
            parts.append(d)
        x += glyph.width * scale + tracking
    return " ".join(parts), x


def _emblem(x: float, y: float, size: float) -> str:
    k = size / 512.0
    return f"""  <g transform="translate({x:.2f} {y:.2f}) scale({k:.5f})">
    <defs>
      <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stop-color="#18362B"/><stop offset="1" stop-color="#091612"/>
      </linearGradient>
      <linearGradient id="spark" x1="0" y1="1" x2="1" y2="0">
        <stop offset="0" stop-color="#D9FF3B"/><stop offset="1" stop-color="#FFB52E"/>
      </linearGradient>
    </defs>
    <rect width="512" height="512" rx="120" fill="url(#bg)"/>
    <rect x="16" y="16" width="480" height="480" rx="106" fill="none" stroke="#FFFFFF" stroke-opacity=".07" stroke-width="2"/>
    <circle cx="244" cy="276" r="112" fill="none" stroke="{PAPER}" stroke-width="54" stroke-dasharray="602.1 101.6"/>
    <line x1="252" y1="268" x2="344" y2="176" stroke="#D9FF3B" stroke-width="26" stroke-linecap="round"/>
    <circle cx="244" cy="276" r="20" fill="{PAPER}"/>
    <path d="M388 68 Q395 123 450 130 Q395 137 388 192 Q381 137 326 130 Q381 123 388 68 Z" fill="url(#spark)"/>
    <path d="M388 101 Q391 127 417 130 Q391 133 388 159 Q385 133 359 130 Q385 127 388 101 Z" fill="{PAPER}" fill-opacity=".92"/>
    <circle cx="438" cy="84" r="9" fill="#FFB52E"/>
  </g>"""


def main() -> None:
    bold = _font("instrumentsans.woff2", {"wght": 700})
    italic = _font("instrument-italic.woff2")

    size_name = 110.0
    size_ia = 124.0
    base_y = 99.0
    x0 = 154.0

    size_ia = 112.0
    d_octan, w_octan = _text_path(bold, "Oracu", size_name, tracking=-3.4)
    x_ia = x0 + w_octan + 10.0
    d_ia, w_ia = _text_path(italic, "litro", size_ia, tracking=-2.0)
    total_w = x_ia + w_ia + 14.0

    pad = 4.0
    w, h = 132.0, 140.0
    vb_w = total_w + 12.0
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb_w:.1f} {h:.0f}" role="img" aria-label="Oraculitro">
  <title>Oraculitro · gasolina con vista al futuro</title>
{_emblem(pad, pad, w)}
  <g transform="translate(0 {base_y:.1f})">
    <g transform="translate({x0:.2f} 0)"><path d="{d_octan}" fill="{INK}"/></g>
    <g transform="translate({x_ia:.2f} 0)">
      <rect x="-5" y="{-size_ia * 0.96:.1f}" width="{w_ia + 15:.2f}" height="{size_ia * 0.82:.1f}" rx="11" fill="{LIME}"/>
      <path d="{d_ia}" fill="{INK}"/>
    </g>
  </g>
</svg>
"""
    OUT.write_text(svg, encoding="utf-8")
    print("escrito", OUT, f"(ancho {vb_w:.0f})")


if __name__ == "__main__":
    main()
