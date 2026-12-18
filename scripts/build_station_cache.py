"""Construye una caché compacta con los volcados diarios de estaciones.

Uso: python -m scripts.build_station_cache [días]
Genera data/station_cache.npz con las matrices de precios de gasolina 95 y
diésel A, los metadatos de cada estación y las fechas.
"""
from __future__ import annotations

import gzip
import json
import sys
import time
from pathlib import Path

import numpy as np

from app import brands
from app.station_features import SEG_INDEX
from app.station_model import HIST_DIR

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "station_cache.npz"


def main() -> None:
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 365
    t0 = time.time()
    files = sorted(HIST_DIR.glob("*.json.gz"))
    files = files[-days:]
    print(f"Leyendo {len(files)} días: {files[0].name[:10]} → {files[-1].name[:10]}", flush=True)
    dates = [p.name[:10] for p in files]
    sindex: dict[str, int] = {}
    sids: list[str] = []
    meta: dict[str, dict] = {}
    prices: list[dict[str, dict[str, float]]] = []
    for n, path in enumerate(files):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            day = json.load(fh)
        prices.append(day)
        for sid, d in day.items():
            if sid not in sindex:
                sindex[sid] = len(sids)
                sids.append(sid)
                meta[sid] = {
                    "prov": str(d.get("prov") or "0").strip(),
                    "ccaa": str(d.get("ccaa") or "0").strip(),
                    "rotulo": d.get("rotulo", ""),
                    "lat": d.get("lat"), "lng": d.get("lng"),
                }
            else:
                m = meta[sid]
                if not m["rotulo"] and d.get("rotulo"):
                    m["rotulo"] = d["rotulo"]
                if m["lat"] is None and d.get("lat") is not None:
                    m["lat"], m["lng"] = d.get("lat"), d.get("lng")
        if (n + 1) % 60 == 0:
            print(f"  {n+1}/{len(files)} días · {len(sids)} estaciones · "
                  f"{time.time()-t0:.0f} s", flush=True)

    S, T = len(sids), len(dates)
    P_g95 = np.full((S, T), np.nan, dtype=np.float32)
    P_dsl = np.full((S, T), np.nan, dtype=np.float32)
    for t, day in enumerate(prices):
        for sid, d in day.items():
            j = sindex[sid]
            p = d.get("p") or {}
            if "g95e5" in p:
                P_g95[j, t] = p["g95e5"]
            if "gasoleo-a" in p:
                P_dsl[j, t] = p["gasoleo-a"]

    def to_int(code: str, default: int = 0) -> int:
        try:
            return int(str(code).strip())
        except Exception:
            return default

    prov = np.array([to_int(meta[s]["prov"]) for s in sids], dtype=np.int16)
    ccaa = np.array([to_int(meta[s]["ccaa"]) for s in sids], dtype=np.int16)
    norm = [brands.normalize(meta[s]["rotulo"]) for s in sids]
    brand_names = sorted({n[0] for n in norm} | {"Independiente"})
    bmap = {name: k for k, name in enumerate(brand_names)}
    brand = np.array([bmap[n[0]] for n in norm], dtype=np.int16)
    segment = np.array([SEG_INDEX.get(n[2], 4) for n in norm], dtype=np.int8)
    lat = np.array([meta[s]["lat"] if meta[s]["lat"] is not None else np.nan for s in sids], dtype=np.float32)
    lng = np.array([meta[s]["lng"] if meta[s]["lng"] is not None else np.nan for s in sids], dtype=np.float32)
    np.savez_compressed(
        OUT, dates=np.array(dates), sids=np.array(sids),
        P_g95=P_g95, P_diesel=P_dsl, prov=prov, ccaa=ccaa, brand=brand,
        segment=segment, lat=lat, lng=lng, brands=np.array(brand_names),
    )
    miss95 = float(1 - np.isfinite(P_g95).mean())
    missd = float(1 - np.isfinite(P_dsl).mean())
    print(f"Guardado {OUT} · {S} estaciones × {T} días · "
          f"gasolina falta {miss95*100:.1f} % · diésel falta {missd*100:.1f} % · "
          f"{time.time()-t0:.0f} s")


if __name__ == "__main__":
    main()
