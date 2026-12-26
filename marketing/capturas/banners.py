"""Genera cabeceras de marca para YouTube y X con los colores de CocheIA.

Uso: python marketing/capturas/banners.py
Salida: marketing/assets/banner-youtube-2560x1440.png y banner-x-1500x500.png
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "assets"

MARK = """<svg viewBox="0 0 512 512" width="{size}" height="{size}" aria-hidden="true">
  <rect width="512" height="512" rx="120" fill="#0F241C"/>
  <circle cx="244" cy="276" r="112" fill="none" stroke="#F5F1E6" stroke-width="54" stroke-dasharray="602.1 101.6"/>
  <line x1="252" y1="268" x2="344" y2="176" stroke="#D9FF3B" stroke-width="26" stroke-linecap="round"/>
  <circle cx="244" cy="276" r="20" fill="#F5F1E6"/>
  <path d="M388 68 Q395 123 450 130 Q395 137 388 192 Q381 137 326 130 Q381 123 388 68 Z" fill="#FFB52E"/>
  <path d="M388 101 Q391 127 417 130 Q391 133 388 159 Q385 133 359 130 Q385 127 388 101 Z" fill="#F5F1E6" fill-opacity=".92"/>
  <circle cx="438" cy="84" r="9" fill="#FFB52E"/>
</svg>"""

TEMPLATE = """<!doctype html><html lang="es"><head><meta charset="utf-8"><style>
  html,body {{ margin:0; width:{w}px; height:{h}px; overflow:hidden; }}
  body {{
    background: radial-gradient(120% 140% at 12% 10%, #1b3d30 0%, #0F241C 55%, #0a1713 100%);
    color:#f7f4ed; font-family: Georgia, 'Times New Roman', serif;
    display:flex; align-items:center; justify-content:center;
  }}
  .wrap {{ width:{inner}px; display:flex; flex-direction:column; align-items:center; gap:{gap}px; text-align:center; }}
  .brand {{ display:flex; align-items:center; gap:{gap}px; }}
  .name {{ font-family: Arial, Helvetica, sans-serif; font-weight:800; color:#D9FF3B; font-size:{name}px; letter-spacing:{ls}px; }}
  .sub {{ font-family: Arial, Helvetica, sans-serif; color:#f7f4ed; opacity:.85; font-size:{sub}px; letter-spacing:{sls}px; }}
  h1 {{ margin:0; font-weight:400; font-size:{title}px; line-height:1.02; letter-spacing:-1px; }}
  h1 em {{ font-style:italic; color:#FFB52E; }}
  .rule {{ width:{rule}px; height:6px; border-radius:3px; background:#FFB52E; }}
  .foot {{ font-family: Arial, Helvetica, sans-serif; color:#f7f4ed; opacity:.8; font-size:{foot}px; }}
</style></head><body>
  <div class="wrap">
    <div class="brand">{mark}<span class="name">CocheIA</span></div>
    <h1>¿Llenar hoy<br>o <em>esperar?</em></h1>
    <div class="rule"></div>
    <div class="sub">EL PARTE DE LA GASOLINA · ESPAÑA</div>
    <div class="foot">Precio previsto por gasolinera · Gratis · Sin registro</div>
  </div>
</body></html>"""


def shot(page, w, h, inner, gap, name, title, sub, foot, ls, sls, mark_size, rule):
    html = TEMPLATE.format(
        w=w, h=h, inner=inner, gap=gap, name=int(mark_size * 0.34), sub=sub, foot=foot,
        title=title, ls=ls, sls=sls, mark=MARK.replace("{size}", str(mark_size)), rule=rule,
    )
    page.set_viewport_size({"width": w, "height": h})
    page.set_content(html)
    page.wait_for_timeout(200)
    out = OUT / name
    page.screenshot(path=str(out))
    print("ok", name)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        # YouTube: 2560x1440, todo el texto dentro de la zona segura central (1546x423).
        shot(page, 2560, 1440, 1400, 34, "banner-youtube-2560x1440.png", 150, 40, 34, 10, 6, 180, 260)
        # X: 1500x500.
        shot(page, 1500, 500, 1180, 16, "banner-x-1500x500.png", 74, 20, 18, 6, 3, 86, 140)
        browser.close()


if __name__ == "__main__":
    main()
