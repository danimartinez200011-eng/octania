"""Servidor web: API JSON + interfaz estática."""
from __future__ import annotations

import os
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db, market, service, station_gbm
from .config import CCAA, FUELS, HORIZONS, PROVINCES, STATIC

_warm = False
AUTO_MINUTES = max(1.0, float(os.environ.get("OCTANIA_AUTO_MINUTES", "15")))
_auto_stop = threading.Event()
_last_manual_refresh = {"at": 0.0}


def _warmup() -> None:
    global _warm
    if _warm:
        return
    _warm = True
    try:
        service.refresh(force=False)
    except Exception:
        pass
    try:
        station_gbm.warm()
    except Exception:
        pass


def _auto_loop() -> None:
    """Actualiza todo cada pocos minutos mientras el servidor está encendido."""
    service._SCHEDULER.update({"enabled": True, "interval_minutes": AUTO_MINUTES,
                               "next_run": None, "last_tick": None})
    if _auto_stop.wait(45):
        return
    while not _auto_stop.is_set():
        try:
            service.auto_update_step()
        except Exception:
            pass
        now = datetime.now(timezone.utc)
        service._SCHEDULER["last_tick"] = now.isoformat(timespec="seconds")
        nxt = datetime.fromtimestamp(time.time() + AUTO_MINUTES * 60, tz=timezone.utc)
        service._SCHEDULER["next_run"] = nxt.isoformat(timespec="seconds")
        if _auto_stop.wait(AUTO_MINUTES * 60):
            break


@asynccontextmanager
async def lifespan(_app):
    _auto_stop.clear()
    threading.Thread(target=_warmup, daemon=True).start()
    threading.Thread(target=_auto_loop, daemon=True).start()
    try:
        yield
    finally:
        _auto_stop.set()
        service._SCHEDULER["enabled"] = False


app = FastAPI(title="Oraculitro", docs_url="/api/docs", redoc_url=None, lifespan=lifespan)
# El frontend se puede servir desde otro dominio (por ejemplo GitHub Pages).
# La API es pública y de solo lectura; se puede limitar con OCTANIA_CORS_ORIGINS
# (lista separada por comas). El panel de refresco no se abre a otros orígenes.
_CORS = [o.strip() for o in os.environ.get("OCTANIA_CORS_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=_CORS or ["*"],
                   allow_methods=["GET", "OPTIONS"], allow_headers=["*"])
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


@app.middleware("http")
async def _static_no_cache(request, call_next):
    """El navegador revalida CSS y JS: una edición se ve sin borrar caché."""
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(), microphone=()")
    return response


@app.get("/")
def index():
    return FileResponse(str(STATIC / "index.html"))


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(str(STATIC / "manifest.webmanifest"),
                        media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(str(STATIC / "sw.js"), media_type="application/javascript",
                        headers={"Cache-Control": "no-cache",
                                 "Service-Worker-Allowed": "/"})


@app.get("/api/scopes")
def scopes():
    return {
        "fuels": [{"code": k, "label": v} for k, v in FUELS.items()],
        "ccaa": [{"slug": k, "name": v[0]} for k, v in CCAA.items()],
        "provinces": [{"slug": k, "name": v[0], "ccaa": v[2]}
                      for k, v in PROVINCES.items()],
    }


@app.get("/api/forecast")
def forecast(
    fuel: str = Query("g95e5"),
    scope: str = Query("nacional"),
    provincia: str | None = Query(None),
    ccaa: str | None = Query(None),
):
    if fuel not in FUELS:
        raise HTTPException(400, "Combustible no válido")
    if scope not in ("nacional", "ccaa", "provincia"):
        raise HTTPException(400, "Ámbito no válido")
    if scope == "provincia":
        if not provincia or provincia not in PROVINCES:
            raise HTTPException(400, "Provincia no válida")
        ccaa = None
    elif scope == "ccaa":
        if not ccaa or ccaa not in CCAA:
            raise HTTPException(400, "Comunidad no válida")
        provincia = None
    else:
        provincia = ccaa = None
    try:
        return service.analyse(fuel, scope, provincia, ccaa=ccaa)
    except Exception as exc:
        raise HTTPException(503, str(exc))


@app.get("/api/stations")
def stations(
    fuel: str = Query("g95e5"),
    scope: str = Query("ccaa"),
    provincia: str | None = Query(None),
    ccaa: str | None = Query(None),
    horizon: int = Query(14),
):
    """Precio de hoy y precio previsto de cada gasolinera de la zona."""
    if fuel not in FUELS:
        raise HTTPException(400, "Combustible no válido")
    if horizon not in HORIZONS:
        raise HTTPException(400, "Plazo no válido")
    if scope == "provincia":
        if not provincia or provincia not in PROVINCES:
            raise HTTPException(400, "Provincia no válida")
        zona = provincia
    elif scope == "ccaa":
        if not ccaa or ccaa not in CCAA:
            raise HTTPException(400, "Comunidad no válida")
        zona = ccaa
    elif scope == "nacional":
        zona = None
    else:
        raise HTTPException(400, "Ámbito no válido")
    try:
        return service.stations(fuel, scope, zona, horizon)
    except Exception as exc:
        raise HTTPException(503, str(exc))


@app.get("/api/nearby")
def nearby(
    fuel: str = Query("g95e5"),
    lat: str | None = Query(None),
    lng: str | None = Query(None),
    horizon: int = Query(1),
    limit: int = Query(30),
):
    """Gasolineras más cercanas a una ubicación, con precio de hoy y previsión."""
    if fuel not in FUELS:
        raise HTTPException(400, "Combustible no válido")
    if horizon not in HORIZONS:
        raise HTTPException(400, "Plazo no válido")
    if lat is None or lng is None:
        raise HTTPException(400, "Faltan las coordenadas")
    try:
        la, lo = float(lat), float(lng)
    except ValueError:
        raise HTTPException(400, "Coordenadas no válidas")
    if not (-90.0 <= la <= 90.0 and -180.0 <= lo <= 180.0):
        raise HTTPException(400, "Coordenadas no válidas")
    try:
        return service.nearby(fuel, la, lo, horizon, limit)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(503, str(exc))


@app.get("/api/station/{station_id}")
def station(station_id: str, fuel: str = Query("g95e5"),
            horizon: int = Query(14), scope: str | None = Query(None),
            zona: str | None = Query(None)):
    """Ficha de una gasolinera: precio, previsión, banda, motivos y vecinas."""
    if fuel not in FUELS:
        raise HTTPException(400, "Combustible no válido")
    if horizon not in HORIZONS:
        raise HTTPException(400, "Plazo no válido")
    try:
        return service.station_detail(station_id, fuel, horizon, scope, zona)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(503, str(exc))


@app.get("/api/regions")
def regions(fuel: str = Query("g95e5")):
    """Precio medio de hoy y número de gasolineras de cada comunidad."""
    if fuel not in FUELS:
        raise HTTPException(400, "Combustible no válido")
    try:
        return service.regions(fuel)
    except Exception as exc:
        raise HTTPException(503, str(exc))


@app.get("/api/accuracy")
def accuracy(scope: str = "nacional"):
    out = {}
    with db.conn() as c:
        for fuel in FUELS:
            out[fuel] = service._live_accuracy(c, scope, fuel)
        row = c.execute("SELECT v FROM meta WHERE k='last_refresh'").fetchone()
        out["last_refresh"] = row["v"] if row else None
    out["scope"] = scope
    out["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return out


@app.get("/api/status")
def status():
    """Frescura de precios, prensa, mercado, modelo y actualización automática."""
    try:
        return service.status()
    except Exception as exc:
        raise HTTPException(503, str(exc))


@app.get("/api/news")
def news(force: bool = Query(False)):
    """Titulares y señal. Con force=true se descargan de nuevo y, si la señal
    cambia, se invalida la previsión en caché para reaccionar al momento."""
    try:
        if force:
            out = service.react_to_news(force=True)
            out["items"] = out["items"][:20]
            return out
        items = service.sources.load_news()
        sig = service.sources.news_signal(items)
        return {"signal": sig, "items": items[:20],
                "fetched_at": service.sources.news_fetched_at(), "changed": False}
    except Exception as exc:
        raise HTTPException(503, str(exc))


@app.get("/api/live")
def live(force: bool = Query(False)):
    """Panel en vivo: Brent, euro-dólar, prensa de última hora y señal."""
    try:
        return service.live(force_news=force)
    except Exception as exc:
        raise HTTPException(503, str(exc))


@app.get("/api/market")
def market_quotes(force: bool = Query(False)):
    """Brent y euro-dólar ahora mismo (Yahoo Finance, con FRED de respaldo)."""
    return market.live_quotes(force=force)


@app.post("/api/refresh")
def refresh():
    """Actualización completa a petición del usuario (con espera mínima de 15 s)."""
    now = time.monotonic()
    if now - _last_manual_refresh["at"] < 15:
        raise HTTPException(429, "Espera unos segundos antes de volver a actualizar.")
    _last_manual_refresh["at"] = now
    return service.refresh(force=True)


@app.get("/api/health")
def health():
    with db.conn() as c:
        n = c.execute("SELECT COUNT(*) n FROM predictions").fetchone()["n"]
        resolved = c.execute("SELECT COUNT(*) n FROM predictions WHERE actual IS NOT NULL").fetchone()["n"]
        row = c.execute("SELECT v FROM meta WHERE k='last_refresh'").fetchone()
    return {
        "ok": True,
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "predictions": n,
        "resolved": resolved,
        "last_refresh": row["v"] if row else None,
    }
