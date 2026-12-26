"""Mercado en vivo: Brent y euro-dólar.

Fuente principal: Yahoo Finance (sin clave). Si falla, se usa la última
observación diaria de FRED, que ya está descargada para el modelo.
No se inventa ningún precio: si no hay dato, se devuelve el último conocido.
"""
from __future__ import annotations

import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from . import sources

YAHOO_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/"
             "{symbol}?range=5d&interval=1d")
UA = {"User-Agent": "Mozilla/5.0 (compatible; Oraculitro/1.0)"}
TTL = 300  # segundos: el mercado se refresca cada 5 minutos
_CACHE: dict = {"at": 0.0, "data": None}

SYMBOLS = {
    "brent": {"symbol": "BZ=F", "fred": "DCOILBRENTEU", "unit": "USD/barril"},
    "eurusd": {"symbol": "EURUSD=X", "fred": "DEXUSEU", "unit": "USD por euro"},
}


def _iso_from_epoch(value) -> str | None:
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError):
        return None


def _parse_chart(payload: dict) -> dict:
    """Lee la respuesta de Yahoo y devuelve precio, cierre anterior y hora."""
    result = ((payload.get("chart") or {}).get("result") or [None])[0]
    if not isinstance(result, dict):
        raise ValueError("Respuesta de mercado sin resultado")
    meta = result.get("meta") or {}
    price = meta.get("regularMarketPrice")
    prev = meta.get("chartPreviousClose") or meta.get("previousClose")
    if price is None:
        closes = (((result.get("indicators") or {}).get("quote") or [{}])[0].get("close") or [])
        valid = [float(x) for x in closes if x is not None]
        if not valid:
            raise ValueError("Sin precio de mercado")
        price = valid[-1]
        prev = valid[-2] if len(valid) > 1 else valid[-1]
    price = float(price)
    prev = float(prev) if prev is not None else price
    return {
        "value": round(price, 4),
        "prev": round(prev, 4),
        "change": round(price - prev, 4),
        "change_pct": round((price / prev - 1) * 100, 2) if prev else 0.0,
        "as_of": _iso_from_epoch(meta.get("regularMarketTime")),
        "currency": meta.get("currency"),
        "source": "Yahoo Finance",
    }


def _fetch_yahoo(symbol: str) -> dict:
    url = YAHOO_URL.format(symbol=symbol)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=12) as r:
        raw = r.read()
    return _parse_chart(json.loads(raw))


def _from_fred(series_id: str) -> dict:
    rows = sources.load_fred(series_id)
    if len(rows) < 1:
        raise RuntimeError(f"Sin datos de {series_id}")
    day, value = rows[-1]
    prev = rows[-2][1] if len(rows) > 1 else value
    return {
        "value": round(float(value), 4),
        "prev": round(float(prev), 4),
        "change": round(float(value) - float(prev), 4),
        "change_pct": round((value / prev - 1) * 100, 2) if prev else 0.0,
        "as_of": f"{day}T23:59:59+00:00",
        "currency": "USD",
        "source": "FRED (último cierre diario)",
    }


def _one(name: str, force: bool = False) -> dict:
    cfg = SYMBOLS[name]
    try:
        q = _fetch_yahoo(cfg["symbol"])
    except Exception:
        q = _from_fred(cfg["fred"])
        q["stale"] = True
    else:
        q["stale"] = False
    q["unit"] = cfg["unit"]
    q["name"] = "Brent" if name == "brent" else "EUR/USD"
    return q


def cache_info() -> dict:
    """Estado de la última lectura de mercado, sin descargar nada."""
    data = _CACHE.get("data") or {}
    at = float(_CACHE.get("at") or 0.0)
    return {
        "ok": bool(data.get("ok")),
        "fetched_at": data.get("fetched_at"),
        "stale": bool(data.get("stale")),
        "source": data.get("source"),
        "age_seconds": round(max(time.time() - at, 0.0), 1) if at else None,
    }


def live_quotes(force: bool = False) -> dict:
    """Brent y euro-dólar, con caché corta y respaldo diario de FRED."""
    now = time.time()
    if not force and _CACHE["data"] and now - _CACHE["at"] < TTL:
        return _CACHE["data"]
    out: dict = {"ok": False, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_b = pool.submit(_one, "brent", force)
            f_e = pool.submit(_one, "eurusd", force)
            brent, eur = f_b.result(), f_e.result()
        cost = brent["value"] / 158.987 * eur["value"]
        prev_cost = brent["prev"] / 158.987 * eur["prev"]
        cost_pct = (cost / prev_cost - 1) * 100 if prev_cost else 0.0
        if cost_pct > 0.4:
            pressure, label = "up", "Coste del crudo al alza"
        elif cost_pct < -0.4:
            pressure, label = "down", "Coste del crudo a la baja"
        else:
            pressure, label = "flat", "Coste del crudo estable"
        sources_used = sorted({brent["source"], eur["source"]})
        out.update({
            "ok": True,
            "brent": brent,
            "eurusd": eur,
            "crude_cost_eur_l": round(cost, 4),
            "crude_cost_prev": round(prev_cost, 4),
            "crude_cost_pct": round(cost_pct, 2),
            "pressure": pressure,
            "pressure_label": label,
            "stale": bool(brent.get("stale") or eur.get("stale")),
            "source": " · ".join(sources_used),
        })
    except Exception as exc:
        out["error"] = str(exc)[:160]
    _CACHE["at"] = now
    _CACHE["data"] = out
    return out
