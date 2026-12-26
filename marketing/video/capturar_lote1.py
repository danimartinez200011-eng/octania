"""Capturas reales de CocheIA (móvil 540x960 @2x) para los vídeos del lote 1.

Uso: python marketing/video/capturar_lote1.py
Guarda en marketing/video/lote1/capturas/
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "https://octania-app.github.io/octania/"
OUT = Path(__file__).resolve().parent / "lote1" / "capturas"


def main() -> int:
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
        ctx.add_init_script(
            "try{localStorage.setItem('octania-consent-v1',JSON.stringify("
            "{decision:'rejected',ads:false,measure:false}));}catch(e){}"
        )
        page = ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=120000)
        page.wait_for_function(
            "() => { const t = document.querySelector('#current'); return t && /\\d,\\d/.test(t.textContent); }",
            timeout=120000,
        )
        page.wait_for_timeout(2000)
        page.screenshot(path=str(OUT / "01-inicio.png"))
        print("ok 01-inicio.png", flush=True)

        opts = page.eval_on_selector_all("#scope option", "els => els.map(e => [e.value, e.textContent.trim()])")
        print("scope options (muestra):", opts[:6], "... total", len(opts))
        print("scope option sevilla:", [o for o in opts if "sevilla" in (o[1] or "").lower()][:5])

        # Precio y previsión (primer plano real de los bloques)
        page.locator(".lead").screenshot(path=str(OUT / "02-precio.png"))
        page.locator("#recoCard").screenshot(path=str(OUT / "03-reco.png"))
        page.locator("#horizons").screenshot(path=str(OUT / "04-plazos.png"))
        print("ok 02-precio / 03-reco / 04-plazos", flush=True)

        # Filtro de provincia: Sevilla
        sev = page.eval_on_selector(
            "#scope",
            """el => {
                const o = [...el.options].find(x => /sevilla/i.test(x.textContent));
                if (!o) return null;
                el.value = o.value;
                el.dispatchEvent(new Event('change', {bubbles: true}));
                return [o.value, o.textContent.trim()];
            }""",
        )
        print("scope sevilla:", sev, flush=True)
        page.wait_for_selector("#stationsTable:not([hidden]) #stations tr", timeout=40000)
        page.wait_for_timeout(1500)
        page.eval_on_selector("#gasolinerasBlock", "el => el.scrollIntoView({block:'start', behavior:'instant'})")
        page.wait_for_timeout(800)
        page.screenshot(path=str(OUT / "05-sevilla-lista.png"))
        print("ok 05-sevilla-lista.png", flush=True)

        # Buscar PLENERGY en la provincia
        page.fill("#stationSearch", "PLENERGY")
        page.wait_for_timeout(1200)
        page.eval_on_selector("#stationsTable", "el => el.scrollIntoView({block:'start', behavior:'instant'})")
        page.evaluate("window.scrollBy({top:-120, behavior:'instant'})")
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUT / "06-sevilla-buscar.png"))
        print("ok 06-sevilla-buscar.png", flush=True)

        # Ficha de la primera gasolinera
        page.fill("#stationSearch", "")
        page.wait_for_timeout(900)
        row = page.query_selector("#stations tr")
        if row:
            row.click()
            page.wait_for_selector("#stationModal:not([hidden]) .modal-card", timeout=15000)
            page.wait_for_timeout(1200)
            page.screenshot(path=str(OUT / "07-ficha.png"))
            page.click("#modalClose")
            print("ok 07-ficha.png", flush=True)

        # Otra provincia: Madrid y Santander
        for slug, name in (("madrid", "08-madrid"), ("cantabria", "09-cantabria")):
            got = page.eval_on_selector(
                "#scope",
                """(el, key) => {
                    const o = [...el.options].find(x => x.value === key || new RegExp(key,'i').test(x.textContent));
                    if (!o) return null;
                    el.value = o.value;
                    el.dispatchEvent(new Event('change', {bubbles: true}));
                    return o.value;
                }""",
                slug,
            )
            if not got:
                print("scope no encontrado:", slug, flush=True)
                continue
            page.wait_for_timeout(1800)
            page.eval_on_selector("#gasolinerasBlock", "el => el.scrollIntoView({block:'start', behavior:'instant'})")
            page.wait_for_timeout(700)
            page.screenshot(path=str(OUT / f"{name}.png"))
            print("ok", name, got, flush=True)

        # Portada con ámbito nacional de nuevo
        page.eval_on_selector(
            "#scope",
            """el => { const o = [...el.options].find(x => /^nacional|españa/i.test(x.textContent) || x.value==='nacional'); if (o) { el.value=o.value; el.dispatchEvent(new Event('change',{bubbles:true})); } return o ? o.value : null; }""",
        )
        page.wait_for_timeout(1600)
        page.evaluate("window.scrollTo({top:0, behavior:'instant'})")
        page.wait_for_timeout(700)
        page.screenshot(path=str(OUT / "10-portada.png"))
        print("ok 10-portada.png", flush=True)

        # Ticker / cabecera y estado
        page.locator(".topline").screenshot(path=str(OUT / "11-cabecera.png"))
        print("ok 11-cabecera.png", flush=True)
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
