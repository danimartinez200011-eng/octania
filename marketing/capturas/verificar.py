"""Comprueba en directo que la web pública de CocheIA abre sin clave y sin errores.

Uso: python marketing/capturas/verificar.py
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "https://octania-app.github.io/octania/"
OUT = Path(__file__).resolve().parent.parent / "assets"


def main() -> int:
    errores = []
    with sync_playwright() as p:
        browser = p.chromium.launch()

        # Móvil: debe abrir directamente sin pantalla de clave.
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  locale="es-ES")
        page = ctx.new_page()
        page.on("console", lambda m: errores.append("console:" + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errores.append("pageerror:" + str(e)))
        page.goto(URL, wait_until="domcontentloaded", timeout=90000)
        page.wait_for_function(
            "() => { const t = document.querySelector('#current'); return t && /\\d,\\d/.test(t.textContent); }",
            timeout=90000,
        )
        page.wait_for_timeout(1500)
        print("gate:", page.locator("#octaniaGate").count(),
              "| precio:", page.locator("#current").inner_text(),
              "| prevision:", page.locator("#pred14").inner_text())
        print("footer legal:", page.locator(".footer-links a").count(),
              "| ads cargados:", page.locator(".ad-slot").count())
        print("enlaces legales:", [a.get_attribute("href") for a in page.locator(".footer-links a").all()])
        page.screenshot(path=str(OUT / "11-publica-movil.png"))
        ctx.close()

        # Escritorio: captura y comprobación de errores.
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="es-ES")
        page = ctx.new_page()
        page.on("console", lambda m: errores.append("console:" + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errores.append("pageerror:" + str(e)))
        page.goto(URL, wait_until="domcontentloaded", timeout=90000)
        page.wait_for_function(
            "() => { const t = document.querySelector('#current'); return t && /\\d,\\d/.test(t.textContent); }",
            timeout=90000,
        )
        page.wait_for_timeout(1200)
        page.screenshot(path=str(OUT / "10-publica-escritorio.png"))
        ctx.close()
        browser.close()
    print("errores:", errores or "ninguno")
    return 1 if errores else 0


if __name__ == "__main__":
    raise SystemExit(main())
