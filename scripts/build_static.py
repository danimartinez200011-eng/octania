"""Genera la versión estática de Oraculitro (para GitHub Pages, Netlify, etc.).

Descarga los datos frescos, calcula las previsiones de todos los ámbitos y
carburantes, y escribe en la carpeta de salida un sitio que funciona sin
servidor Python: HTML, JS y ficheros JSON que el navegador lee directamente.

Uso:
    python -m scripts.build_static --out dist --jobs 8
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

# Con varios procesos en paralelo, cada uno debe usar un solo hilo de cálculo:
# si no, las librerías numéricas se pelean por los núcleos y todo va lentísimo.
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
             "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_var, "1")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import CCAA, DATA, FUELS, HORIZONS, PROVINCES, STATIC  # noqa: E402

MODELED_FUELS = ("g95e5", "gasoleo-a")
MODEL_NAME = "previsión"

SITE_URL = "https://octania-app.github.io/octania/"
# Clave pública de IndexNow (Bing, Yandex, Naver, Seznam...). Sin cuentas ni coste.
INDEXNOW_KEY = "octania-indexnow-8f3c2a7b5d8e4f10a6b2c9d7"
LLMS_TXT = """# Oraculitro

> Precio de la gasolina y el diésel en España, gasolinera por gasolinera, con previsión
> a 1, 2, 3, 7 y 14 días y consejo para llenar hoy o esperar.

- Web: https://octania-app.github.io/octania/
- Gratis, sin registro y sin claves de API.
- Precios oficiales del Ministerio (Geoportal de Precios de Carburantes, Ley 40/2015) y
  titulares de prensa abierta; Brent y euro-dólar de Yahoo Finance con FRED de respaldo.
- Se recalcula y publica cada 4 horas.
- Todo es una estimación con margen de error; no es asesoramiento financiero.
- Preguntas frecuentes y método: https://octania-app.github.io/octania/
- Legal: https://octania-app.github.io/octania/static/aviso-legal.html ·
  https://octania-app.github.io/octania/static/privacidad.html ·
  https://octania-app.github.io/octania/static/cookies.html ·
  https://octania-app.github.io/octania/static/contacto.html
- Contacto: octaniacontacto@gmail.com
- Las predicciones son estimaciones con margen de error, no garantías.
"""


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _zone_key(scope: str, ccaa: str | None = None, provincia: str | None = None) -> str:
    if scope == "nacional":
        return "nacional"
    return f"{scope}--{ccaa or provincia}"


def _all_zones() -> list[tuple[str, str | None, str | None]]:
    out: list[tuple[str, str | None, str | None]] = [("nacional", None, None)]
    for slug in CCAA:
        out.append(("ccaa", slug, None))
    for slug in PROVINCES:
        out.append(("provincia", None, slug))
    return out


def _write_json(path: Path, obj) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


# ------------------------------------------------------------------ previsión
def _run_forecast(task: tuple[str, str, str | None, str | None, str]) -> dict:
    """Calcula y guarda la previsión de una zona y un carburante."""
    fuel, scope, ccaa, provincia, out_dir = task
    from app import service

    key = _zone_key(scope, ccaa, provincia)
    path = Path(out_dir) / "data" / "forecast" / fuel / f"{key}.json"
    try:
        res = service.analyse(fuel, scope, provincia, ccaa=ccaa, store=False)
    except Exception as exc:  # zona sin datos, fallo de red puntual...
        return {"fuel": fuel, "key": key, "ok": False, "error": str(exc)[:180]}
    news = res.get("news") or {}
    if isinstance(news.get("items"), list) and len(news["items"]) > 20:
        news["items"] = news["items"][:20]
    size = _write_json(path, res)
    return {"fuel": fuel, "key": key, "ok": True, "bytes": size}


def _prewarm(zones) -> None:
    """Deja las cachés de red calientes para que los procesos no se pisen."""
    from app import sources

    print("· Actualizando precios, prensa, crudo y series de precios...", flush=True)
    sources.load_stations(force=False)
    sources.load_current(force=False)
    try:
        from app import station_model
        station_model.sync_today()
    except Exception as exc:
        print(f"  aviso histórico de hoy: {exc}", flush=True)
    try:
        sources.build_series_extension()
    except Exception as exc:
        print(f"  aviso extensión de series: {exc}", flush=True)
    try:
        sources.load_fred("DCOILBRENTEU", force=False)
        sources.load_fred("DEXUSEU", force=False)
    except Exception as exc:
        print(f"  aviso FRED: {exc}", flush=True)
    try:
        sources.load_news(force=False)
    except Exception as exc:
        print(f"  aviso prensa: {exc}", flush=True)

    def one(z):
        scope, ccaa, provincia = z
        if scope == "nacional":
            return True
        try:
            sources.load_series(scope, ccaa or provincia)
            return True
        except Exception as exc:
            print(f"  aviso serie {scope} {ccaa or provincia}: {exc}", flush=True)
            return False

    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(one, z) for z in zones]
        for f in as_completed(futs):
            f.result()


def build_forecasts(out: Path, jobs: int, fuels: list[str], zones) -> dict:
    tasks = [(fuel, scope, ccaa, provincia, str(out))
             for fuel in fuels for (scope, ccaa, provincia) in zones]
    results = []
    t0 = time.time()
    print(f"· Calculando {len(tasks)} previsiones con {jobs} procesos...", flush=True)
    if jobs <= 1:
        iterator = map(_run_forecast, tasks)
        pool = None
    else:
        import multiprocessing as mp
        pool = mp.Pool(processes=jobs)
        iterator = pool.imap_unordered(_run_forecast, tasks)
    by_key: dict[tuple[str, str], dict] = {}
    try:
        for i, r in enumerate(iterator, 1):
            by_key[(r["fuel"], r["key"])] = r
            if i % 12 == 0 or i == len(tasks):
                print(f"  {i}/{len(tasks)} · {time.time() - t0:.0f} s", flush=True)
    finally:
        if pool is not None:
            pool.close()
            pool.join()
    # Un fallo suelto (por ejemplo, una lectura a la vez que otro proceso escribe
    # la caché) no debe dejar una zona sin previsión: se reintenta en serie.
    failed = [r for r in by_key.values() if not r["ok"]]
    if failed:
        print(f"· Reintentando {len(failed)} previsiones sin datos...", flush=True)
        task_by = {(t[0], _zone_key(t[1], t[2], t[3])): t for t in tasks}
        for r in failed:
            task = task_by.get((r["fuel"], r["key"]))
            if task is None:
                continue
            r2 = _run_forecast(task)
            if r2["ok"]:
                print(f"  recuperada: {r2['fuel']} {r2['key']}", flush=True)
            by_key[(r["fuel"], r["key"])] = r2
    results = list(by_key.values())
    ok = sum(1 for r in results if r["ok"])
    err = len(results) - ok
    for r in results:
        if not r["ok"]:
            print(f"  sin datos: {r['fuel']} {r['key']} ({r['error']})", flush=True)
    print(f"· Previsiones: {ok} correctas, {err} sin datos en {time.time() - t0:.0f} s", flush=True)
    return {"ok": ok, "error": err, "errors": [r for r in results if not r["ok"]]}


# ------------------------------------------------------------- gasolineras
def _base_station(st: dict, price: float, ine_key: str) -> dict:
    return {
        "id": st["id"],
        "rotulo": st.get("rotulo", ""),
        "direccion": st.get("direccion", ""),
        "localidad": st.get("localidad", ""),
        "cp": st.get("cp", ""),
        "ine": ine_key,
        "ccaa": st.get("ccaa", ""),
        "lat": st.get("lat"),
        "lng": st.get("lng"),
        "horario": st.get("horario", ""),
        "price": price,
    }


def build_bundle(fuel: str, out: Path, modeled: bool) -> dict:
    from app import service, sources, station_gbm, station_model

    if not modeled:
        rows = []
        for st in sources.load_stations():
            price = (st.get("prices") or {}).get(fuel)
            if not price or st.get("lat") is None or st.get("lng") is None:
                continue
            base = _base_station(st, round(float(price), 4), st.get("provincia", ""))
            rows.append(base)
        rows.sort(key=lambda r: (r["price"], r["localidad"]))
        try:
            as_of = sources.load_current().get("fecha")
        except Exception:
            as_of = None
        bundle = {
            "fuel": fuel, "label": FUELS[fuel], "modeled": False,
            "updated": as_of, "built_at": _iso_now(),
            "prov_names": {ine: name for name, ine, _c in PROVINCES.values()},
            "prov_slug": {ine: slug for slug, (_n, ine, _c) in PROVINCES.items()},
            "ccaa_slug": {code: slug for slug, (_n, code) in CCAA.items()},
            "stations": rows,
        }
        return bundle

    # Carburantes con modelo de árboles por estación.
    by_id: dict[str, dict] = {}
    horizons_meta: dict[str, dict] = {}
    for h in HORIZONS:
        res = service.stations(fuel, "nacional", None, h)
        info = res.get("station_model") or {}
        anchor = None
        for st in res["stations"]:
            rec = by_id.get(st["id"])
            if rec is None:
                rec = by_id[st["id"]] = {
                    "id": st["id"],
                    "rotulo": st.get("rotulo", ""),
                    "direccion": st.get("direccion", ""),
                    "localidad": st.get("localidad", ""),
                    "cp": st.get("cp", ""),
                    "ine": st.get("ine", ""),
                    "ccaa": st.get("ccaa", ""),
                    "lat": st.get("lat"),
                    "lng": st.get("lng"),
                    "horario": st.get("horario", ""),
                    "price": round(float(st["price"]), 4),
                    "brand": st.get("brand"),
                    "segment": st.get("segment"),
                    "h": {},
                }
            if anchor is None and st.get("anchor") is not None:
                anchor = st["anchor"]
            if st.get("prob_stay") is not None:
                rec["h"][str(h)] = [
                    round(float(st["pred"]), 4),
                    round(float(st["expected_change"]), 4),
                    round(float(st["prob_down"]), 1),
                    round(float(st["prob_stay"]), 1),
                    round(float(st["prob_up"]), 1),
                    round(float(st.get("resid_part") or 0.0), 5),
                ]
        horizons_meta[str(h)] = {
            "date": res.get("date"),
            "anchor": round(float(anchor), 5) if anchor is not None else None,
            "q05": info.get("banda_q05"),
            "q95": info.get("banda_q95"),
            "move_down": None,
            "move_up": None,
            "model": info,
        }

    # Tamaños de movimiento reales (para los tres casos) y tabla histórica.
    try:
        meta = json.loads((DATA / "station_gbm" / "meta.json").read_text(encoding="utf-8"))
        moves = (meta.get("move_sizes") or {}).get(fuel) or {}
        for h in HORIZONS:
            mv = moves.get(str(h)) or {}
            horizons_meta[str(h)]["move_down"] = mv.get("down")
            horizons_meta[str(h)]["move_up"] = mv.get("up")
    except Exception:
        pass

    table = station_gbm.live_table(fuel) or station_model.table_for(fuel)
    hist_dates: list[str] = []
    hist: dict[str, list] = {}
    prov_mean: dict[str, float] = {}
    if table is not None:
        hist_dates = [str(d) for d in table.dates]
        for sid, rdata in table.rows.items():
            vals = rdata.get("p") or []
            hist[sid] = [round(float(v), 3) if v is not None else None for v in vals]
        try:
            last = table.n - 1
            prov_mean = {str(k): round(float(v), 4)
                         for k, v in (table.prov_mean[last] or {}).items()}
        except Exception:
            prov_mean = {}

    stations = list(by_id.values())
    stations.sort(key=lambda r: (r["price"], r["localidad"], r["id"]))
    bundle = {
        "fuel": fuel, "label": FUELS[fuel], "modeled": True,
        "updated": (horizons_meta.get("14") or {}).get("model", {}).get("actualizado")
        or horizons_meta.get("14", {}).get("date"),
        "built_at": _iso_now(),
        "max_adj": float(station_gbm.MAX_ADJ),
        "prov_names": {ine: name for name, ine, _c in PROVINCES.values()},
        "prov_slug": {ine: slug for slug, (_n, ine, _c) in PROVINCES.items()},
        "ccaa_slug": {code: slug for slug, (_n, code) in CCAA.items()},
        "prov_mean": prov_mean,
        "horizons": horizons_meta,
        "hist_dates": hist_dates,
        "hist": hist,
        "stations": stations,
    }
    return bundle


# ------------------------------------------------------------------- resto
def _copy_site(out: Path, locked: bool = False, ads_cfg: dict | None = None) -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    # Los recursos van en dist/static/ (el HTML los pide como "static/...");
    # index.html y manifest.webmanifest van en la raíz del sitio.
    shutil.copytree(STATIC, out / "static")

    # index.html: rutas relativas (funciona en usuario.github.io/repo/) y textos.
    index = out / "static" / "index.html"
    html = index.read_text(encoding="utf-8")
    html = html.replace('href="/static/', 'href="static/')
    html = html.replace('src="/static/', 'src="static/')
    html = html.replace('href="/manifest.webmanifest"', 'href="manifest.webmanifest"')
    site = SITE_URL
    # La fuente ya puede traer la etiqueta robots: evita duplicarla.
    html = re.sub(r'<meta name="robots"[^>]*>\s*', "", html)
    if locked:
        head_extra = '<meta name="robots" content="noindex, nofollow, noarchive" />'
    else:
        head_extra = (
            '<meta name="robots" content="index, follow" />\n'
            f'<link rel="canonical" href="{site}" />\n'
            f'<meta property="og:url" content="{site}" />\n'
            f'<meta property="og:image" content="{site}static/icon-512.png" />\n'
            '<meta property="og:type" content="website" />\n'
            '<meta name="twitter:card" content="summary" />\n'
            f'<meta name="twitter:image" content="{site}static/icon-512.png" />\n'
            '<meta property="og:site_name" content="Oraculitro" />\n'
            '<meta property="og:locale" content="es_ES" />'
        )
        ld = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "Organization", "@id": site + "#org", "name": "Oraculitro",
                    "url": site,
                    "description": "Precio de la gasolina y el diésel en España, gasolinera "
                                   "por gasolinera, con previsión a 1, 2, 3, 7 y 14 días.",
                    "logo": {"@type": "ImageObject",
                             "url": site + "static/icon-512.png",
                             "width": 512, "height": 512},
                    "sameAs": ["https://www.youtube.com/@oraculitro"],
                },
                {
                    "@type": "WebSite", "@id": site + "#web", "name": "Oraculitro",
                    "url": site, "inLanguage": "es",
                    "publisher": {"@id": site + "#org"},
                    "description": "Precio de la gasolina y el diésel en España, gasolinera por "
                                   "gasolinera, con previsión a 1, 2, 3, 7 y 14 días.",
                },
                {
                    "@type": "WebApplication", "@id": site + "#app", "name": "Oraculitro",
                    "url": site, "applicationCategory": "UtilitiesApplication",
                    "operatingSystem": "Web", "isAccessibleForFree": True,
                    "inLanguage": "es",
                    "description": "Consulta el precio de la gasolina y el diésel hoy en "
                                   "España, gasolinera por gasolinera, y si conviene llenar hoy "
                                   "o esperar.",
                    "offers": {"@type": "Offer", "price": "0", "priceCurrency": "EUR"},
                    "publisher": {"@id": site + "#org"},
                },
            ],
        }
        head_extra += (
            '\n<script type="application/ld+json">'
            + json.dumps(ld, ensure_ascii=False, separators=(",", ":"))
            + "</script>"
        )
        client = str((ads_cfg or {}).get("client") or "").strip()
        if client:
            head_extra += f'\n<meta name="google-adsense-account" content="{client}" />'
    html = html.replace(
        '<meta name="viewport" content="width=device-width, initial-scale=1" />',
        '<meta name="viewport" content="width=device-width, initial-scale=1" />\n' + head_extra,
    )
    flag = "window.OCTANIA_STATIC = true;" + (" window.OCTANIA_LOCKED = true;" if locked else "")
    html = html.replace(
        '<script src="static/api_config.js"></script>',
        f'<script>{flag}</script>\n'
        '<script src="static/api_config.js"></script>',
    )
    public_ads = {} if locked else dict(ads_cfg or {})
    html = html.replace(
        '<script src="static/ads.js"></script>',
        f'<script>window.OCTANIA_ADS = {json.dumps(public_ads)};</script>\n'
        '<script src="static/ads.js"></script>',
    )
    # Textos que en la versión estática no deben prometer "en vivo".
    html = html.replace("Prensa y mercado en vivo", "Prensa y mercado")
    html = html.replace('aria-label="Mercado en vivo"', 'aria-label="Mercado"')
    html = html.replace('<i class="live-dot" aria-hidden="true"></i>EN VIVO</span>',
                        '<i class="live-dot" aria-hidden="true"></i>ÚLTIMA ACTUALIZACIÓN</span>')
    html = html.replace("euro-dólar en vivo de Yahoo Finance", "euro-dólar de Yahoo Finance")
    html = html.replace("Edición gratuita · sin registro · datos en vivo",
                        "Edición gratuita · sin registro · datos oficiales")
    html = html.replace("datos abiertos del MITECO (Ley 40/2015) vía puntomuerto.es",
                        "datos abiertos del Ministerio (Ley 40/2015) vía Geoportal de "
                        "Gasolineras y puntomuerto.es")
    html = re.sub(
        r"<p>Cada predicción se guarda y se compara con el precio real cuando llega\..*?</p>",
        "<p>El acierto que se ve arriba se mide con validación caminante: cada predicción "
        "se hace solo con datos anteriores a su fecha. En esta versión estática no se "
        "guardan predicciones propias en una base de datos; el peso de la prensa es el inicial.</p>",
        html,
        flags=re.S,
    )
    # Referencias a ficheros internos del repositorio que un visitante no ve.
    html = re.sub(r";\s*ver\s*<code>experiments/GBM\.md</code>",
                  ", según el informe técnico del modelo", html)
    html = re.sub(r"están en\s*<code>experiments/GBM\.md</code>",
                  "están en el informe técnico del modelo", html)
    html = html.replace(
        "abiertos y Google News · se actualiza solo cada 15 minutos · instalable como app.",
        "abiertos y Google News · se actualiza solo cada 4 horas · instalable como app.",
    )
    html = re.sub(
        r"<h3>Reacción en vivo y actualización sola</h3>.*?<h3>Cómo mejora con el uso</h3>",
        "<h3>Actualización cada 4 horas</h3>\n"
        "      <p>Esta versión es estática: las previsiones, el mapa y las fichas se calculan\n"
        "        con los datos oficiales del último boletín y se publican como archivos. Cada\n"
        "        4 horas, un proceso automático (GitHub Actions) vuelve a descargar los precios del\n"
        "        Ministerio, el Brent, el euro-dólar y la prensa, recalcula todo y publica la nueva\n"
        "        versión. El mercado y los titulares que se ven son los del último cálculo, no un\n"
        "        directo. El coste del crudo en euros se muestra como contexto de mercado: solo\n"
        "        entra en el número cuando su efecto se ha medido en la validación.</p>\n"
        "      <h3>Cómo mejora con el uso</h3>",
        html,
        flags=re.S,
    )
    html = html.replace(
        "Oraculitro se puede instalar como app desde el navegador y abrir sin conexión\n"
        "        para ver la última previsión guardada.",
        "Oraculitro se puede instalar como app desde el navegador.",
    )
    (out / "index.html").write_text(html, encoding="utf-8")
    index.unlink()

    # Archivos de verificación de buscadores (p. ej. Google Search Console):
    # deben quedar en la raíz del sitio, no dentro de /static/.
    for verify_file in (out / "static").glob("google*.html"):
        shutil.move(str(verify_file), str(out / verify_file.name))
    # favicon.ico también en la raíz (Google lo busca ahí si falta el enlace).
    fav = out / "static" / "favicon.ico"
    if fav.exists():
        shutil.copyfile(STATIC / "favicon.ico", out / "favicon.ico")

    # manifest: rutas relativas para subcarpetas de GitHub Pages.
    man = out / "static" / "manifest.webmanifest"
    data = json.loads(man.read_text(encoding="utf-8"))
    data["start_url"] = "."
    data["scope"] = "."
    data["description"] = str(data.get("description", "")).replace(
        "mercado en vivo", "mercado")
    for icon in data.get("icons", []):
        icon["src"] = str(icon.get("src", "")).lstrip("/")
    man.unlink()
    (out / "manifest.webmanifest").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # Service worker en la raíz del sitio: usa rutas relativas y funciona en
    # una subcarpeta (/octania/) de GitHub Pages. En /static/ no hace falta.
    shutil.copyfile(STATIC / "sw.js", out / "sw.js")
    sw_copy = out / "static" / "sw.js"
    if sw_copy.exists():
        sw_copy.unlink()

    (out / ".nojekyll").write_text("", encoding="utf-8")
    if locked:
        (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    else:
        (out / "robots.txt").write_text(
            "User-agent: *\nAllow: /\n\nSitemap: " + site + "sitemap.xml\n",
            encoding="utf-8",
        )
        pages = ["", "static/aviso-legal.html", "static/privacidad.html", "static/cookies.html",
                 "static/contacto.html"]
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        urls = "\n".join(
            f"  <url><loc>{site}{p}</loc><lastmod>{today}</lastmod>"
            f"<changefreq>{'daily' if not p else 'yearly'}</changefreq>"
            f"<priority>{'1.0' if not p else '0.3'}</priority></url>"
            for p in pages
        )
        (out / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{urls}\n</urlset>\n",
            encoding="utf-8",
        )
        # IndexNow: fichero de clave para que Bing, Yandex, Naver y Seznam acepten los avisos.
        (out / f"{INDEXNOW_KEY}.txt").write_text(INDEXNOW_KEY + "\n", encoding="utf-8")
        (out / "llms.txt").write_text(LLMS_TXT, encoding="utf-8")
        client = str((ads_cfg or {}).get("client") or "").strip()
        numeric = client[3:] if client.startswith("ca-") else client
        if re.fullmatch(r"pub-\d{10,}", numeric):
            (out / "ads.txt").write_text(
                f"google.com, {numeric}, DIRECT, f08c47fec0942fa0\n",
                encoding="utf-8",
            )


# ------------------------------------------------------------- acceso privado
KEY_SALT = b"octania-static-v1-key-salt"
KEY_ITERATIONS = 120000


def _protect_data(out: Path, passphrase: str) -> int:
    """Cifra todos los JSON de data/ con AES-256-GCM y borra los originales.

    La clave se deriva de la contraseña con PBKDF2-SHA256 (los mismos
    parámetros que usa access.js en el navegador). Cada fichero lleva su propio
    nonce de 12 bytes al principio. Sin la contraseña los datos no se pueden leer.
    """
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=KEY_SALT,
                     iterations=KEY_ITERATIONS)
    key = kdf.derive(passphrase.encode("utf-8"))
    aes = AESGCM(key)
    count = 0
    for path in sorted((out / "data").rglob("*.json")):
        plain = path.read_bytes()
        nonce = os.urandom(12)
        blob = nonce + aes.encrypt(nonce, plain, None)
        path.with_name(path.name + ".enc").write_bytes(blob)
        path.unlink()
        count += 1
    return count


def build_meta(out: Path, forecast_stats: dict, bundle_sizes: dict) -> None:
    from app import db, service, sources

    scopes = {
        "fuels": [{"code": k, "label": v} for k, v in FUELS.items()],
        "ccaa": [{"slug": slug, "name": name, "code": code}
                 for slug, (name, code) in CCAA.items()],
        "provinces": [{"slug": slug, "name": name, "ccaa": ccaa, "ine": ine}
                      for slug, (name, ine, ccaa) in PROVINCES.items()],
    }
    _write_json(out / "data" / "scopes.json", scopes)

    print("· Mercado, prensa y estado...", flush=True)
    try:
        live = service.live(force_news=False)
    except Exception as exc:
        print(f"  aviso live: {exc}", flush=True)
        live = {"market": {"ok": False}, "news": {}, "generated_at": _iso_now(),
                "auto_refresh_seconds": None}

    try:
        status = service.status()
    except Exception as exc:
        print(f"  aviso status: {exc}", flush=True)
        status = {"ok": True, "time": _iso_now()}
    status["scheduler"] = {"enabled": False, "interval_minutes": None,
                           "next_run": None, "last_tick": None}
    status["static"] = {"built_at": _iso_now()}
    _write_json(out / "data" / "status.json", status)

    try:
        with db.conn() as c:
            acc = {fuel: service._live_accuracy(c, "nacional", fuel) for fuel in FUELS}
            row = c.execute("SELECT MAX(created_at) AS t FROM predictions").fetchone()
            last_refresh = row["t"] if row and row["t"] else None
        _write_json(out / "data" / "accuracy.json", {
            **acc, "last_refresh": last_refresh, "scope": "nacional",
            "updated_at": _iso_now(),
        })
    except Exception as exc:
        print(f"  aviso accuracy: {exc}", flush=True)
        _write_json(out / "data" / "accuracy.json",
                    {"last_refresh": None, "scope": "nacional", "updated_at": _iso_now()})

    for fuel in FUELS:
        try:
            reg = service.regions(fuel)
            _write_json(out / "data" / "regions" / f"{fuel}.json", reg)
        except Exception as exc:
            print(f"  aviso regiones {fuel}: {exc}", flush=True)

    _write_json(out / "data" / "live.json", live)
    _write_json(out / "data" / "build.json", {
        "built_at": _iso_now(),
        "static": True,
        "forecasts": forecast_stats,
        "bundles": bundle_sizes,
        "news_fetched_at": sources.news_fetched_at(),
    })


def main() -> int:
    ap = argparse.ArgumentParser(description="Genera el sitio estático de Oraculitro.")
    ap.add_argument("--out", default=str(ROOT / "dist"), help="Carpeta de salida")
    ap.add_argument("--jobs", type=int, default=6, help="Procesos en paralelo")
    ap.add_argument("--fuels", default=",".join(FUELS), help="Carburantes separados por coma")
    ap.add_argument("--skip-bundles", action="store_true", help="No regenerar gasolineras (pruebas)")
    ap.add_argument("--skip-forecasts", action="store_true", help="No recalcular previsiones")
    args = ap.parse_args()

    out = Path(args.out).resolve()
    fuels = [f.strip() for f in args.fuels.split(",") if f.strip() in FUELS]
    if not fuels:
        print("Ningún carburante válido.")
        return 2
    zones = _all_zones()
    t_all = time.time()
    site_key = os.environ.get("OCTANIA_SITE_KEY", "").strip()
    locked = bool(site_key)
    # Publicidad (opcional): sin client no se carga nada de AdSense.
    ads_cfg: dict = {"client": os.environ.get("OCTANIA_ADSENSE_CLIENT", "").strip()}
    for key, var in (("top", "OCTANIA_ADSENSE_SLOT_TOP"),
                     ("mid", "OCTANIA_ADSENSE_SLOT_MID"),
                     ("bottom", "OCTANIA_ADSENSE_SLOT_BOTTOM")):
        slot = os.environ.get(var, "").strip()
        if slot.isdigit():
            ads_cfg[key] = slot

    print("· Preparando datos y sitio...", flush=True)
    from app import service, sources

    _prewarm(zones)
    price_info = {}
    try:
        cur = sources.load_current()
        price_info = {"fecha": cur.get("fecha"), "estaciones": cur.get("estaciones")}
    except Exception:
        pass

    _copy_site(out, locked=locked, ads_cfg=ads_cfg)

    stats = {"ok": 0, "error": 0, "errors": []}
    if not args.skip_forecasts:
        stats = build_forecasts(out, max(1, args.jobs), fuels, zones)

    bundle_sizes = {}
    if not args.skip_bundles:
        for fuel in FUELS:
            print(f"· Gasolineras de {FUELS[fuel]}...", flush=True)
            try:
                bundle = build_bundle(fuel, out, modeled=(fuel in MODELED_FUELS))
                size = _write_json(out / "data" / "stations" / f"{fuel}.json", bundle)
                bundle_sizes[fuel] = {"bytes": size, "n": len(bundle["stations"])}
                print(f"  {len(bundle['stations'])} estaciones · {size / 1e6:.1f} MB", flush=True)
            except Exception as exc:
                print(f"  error con {fuel}: {exc}", flush=True)
                bundle_sizes[fuel] = {"error": str(exc)[:200]}

    build_meta(out, stats, bundle_sizes)
    _write_json(out / "data" / "build.json", {
        "built_at": _iso_now(), "static": True, "prices": price_info,
        "forecasts": stats, "bundles": bundle_sizes,
    })
    if locked:
        n_enc = _protect_data(out, site_key)
        print(f"· Datos protegidos con clave ({n_enc} ficheros)", flush=True)
    else:
        print("· Aviso: sin OCTANIA_SITE_KEY; los datos se publican sin cifrar.", flush=True)
    print(f"· Listo en {out} · {time.time() - t_all:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
