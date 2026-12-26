"""Captura pantallas de CocheIA en tamaño móvil (1080x1920) para redes.

Uso:
    OCTANIA_KEY="<clave>" python marketing/capturas/capturar.py

Guarda las imágenes en marketing/assets/. No guarda la clave en ningún fichero.
"""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "https://octania-app.github.io/octania/"
OUT = Path(__file__).resolve().parent.parent / "assets"
KEY = os.environ.get("OCTANIA_KEY", "")


def main() -> int:
    if not KEY:
        print("Falta la variable OCTANIA_KEY")
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(
            viewport={"width": 540, "height": 960},
            device_scale_factor=2,
            locale="es-ES",
            user_agent=("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36"),
        )
        page = ctx.new_page()
        page.goto(f"{URL}#k={KEY}", wait_until="domcontentloaded", timeout=90000)
        page.wait_for_function(
            "() => { const t = document.querySelector('#current'); return t && /\\d,\\d/.test(t.textContent); }",
            timeout=90000,
        )
        page.wait_for_timeout(1500)
        page.screenshot(path=str(OUT / "01-inicio.png"))
        print("ok 01-inicio.png")

        # Elige una provincia en el selector de zona (Navarra).
        try:
            value = page.eval_on_selector(
                "#scope",
                """el => {
                    const o = [...el.options].find(x => /navarra/i.test(x.textContent));
                    if (!o) return null;
                    el.value = o.value;
                    el.dispatchEvent(new Event('change', {bubbles: true}));
                    return o.value;
                }""",
            )
            print("scope:", value)
            page.wait_for_selector("#stationsTable:not([hidden]) #stations tr", timeout=30000)
            page.wait_for_timeout(1200)
            page.eval_on_selector("#gasolinerasBlock", "el => el.scrollIntoView({block: 'start', behavior: 'instant'})")
            page.wait_for_timeout(600)
            page.screenshot(path=str(OUT / "02-gasolineras.png"))
            print("ok 02-gasolineras.png")

            # Tabla de gasolineras (precio hoy, esperado y probabilidades).
            page.eval_on_selector("#stationsTable", "el => el.scrollIntoView({block: 'start', behavior: 'instant'})")
            page.evaluate("window.scrollBy({top: -110, behavior: 'instant'})")
            page.wait_for_timeout(900)
            page.screenshot(path=str(OUT / "05-tabla.png"))
            print("ok 05-tabla.png")

            # Bloque de precio de hoy y previsión.
            page.eval_on_selector(".lead", "el => el.scrollIntoView({block: 'start', behavior: 'instant'})")
            page.evaluate("window.scrollBy({top: -70, behavior: 'instant'})")
            page.wait_for_timeout(700)
            page.screenshot(path=str(OUT / "06-precio.png"))
            print("ok 06-precio.png")

            # Primeros planos de los bloques (para cortes con zoom en los vídeos).
            page.locator(".price-block").screenshot(path=str(OUT / "07-hoy.png"))
            page.locator(".forecast-block").screenshot(path=str(OUT / "08-futuro.png"))
            page.locator("#recoCard").screenshot(path=str(OUT / "09-reco.png"))
            print("ok 07-hoy.png, 08-futuro.png, 09-reco.png")

            # Abre la ficha de la primera gasolinera.
            row = page.query_selector("#stations tr")
            if row:
                row.click()
                page.wait_for_selector("#stationModal:not([hidden]) .modal-card", timeout=15000)
                page.wait_for_timeout(1200)
                page.screenshot(path=str(OUT / "03-ficha.png"))
                print("ok 03-ficha.png")
                page.click("#modalClose")
        except Exception as exc:  # noqa: BLE001
            print("aviso capturas de gasolineras:", exc)

        # Bloque de acierto y gráfico.
        try:
            page.eval_on_selector("#chart", "el => el.scrollIntoView({block: 'center'})")
            page.wait_for_timeout(600)
            page.screenshot(path=str(OUT / "04-grafico.png"))
            print("ok 04-grafico.png")
        except Exception as exc:  # noqa: BLE001
            print("aviso gráfico:", exc)

        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
