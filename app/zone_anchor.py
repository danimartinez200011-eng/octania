"""Ancla de tendencia: previsión nacional del modelo de 19 años.

El modelo de gasolineras aprende la desviación propia de cada estación sobre
esta previsión nacional. Las previsiones históricas se generan caminando
(modelo ajustado solo con días anteriores), igual que en producción.
"""
from __future__ import annotations

import gzip
import json
from bisect import bisect_right
from datetime import date, datetime, timezone
from functools import lru_cache

import numpy as np

from . import features, model, sources
from .config import DATA, REFIT_EVERY
from .station_features import load_fred_csv
from .station_model import HIST_DIR

HORIZONS = (1, 2, 3, 7, 14)
FUELS = ("g95e5", "gasoleo-a")
DEFAULT_SPEC = {"set": "S5", "lam": 10.0,
                "stack": [{"family": "delta", "lam": 10.0, "weight": 1.0}]}
FILE = DATA / "zone_anchor.json"


def _ffill_pairs(dates: list[date], rows: list[tuple[str, float]]) -> np.ndarray:
    rows = sorted(rows or [])
    xs = [r[0] for r in rows]
    vs = np.asarray([r[1] for r in rows], dtype=float)
    out = np.full(len(dates), np.nan)
    for n, d in enumerate(dates):
        k = bisect_right(xs, d.isoformat()) - 1
        if k >= 0:
            out[n] = vs[k]
    ok = np.isfinite(out)
    if ok.any() and not ok.all():
        first = int(np.argmax(ok))
        out[:first] = out[first]
        last = first
        for n in range(first + 1, len(out)):
            if np.isfinite(out[n]):
                last = n
            else:
                out[n] = out[last]
    return out


def _mean_from_file(path, fuel: str) -> float | None:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            day = json.load(fh)
        vals = [d["p"][fuel] for d in day.values() if fuel in (d.get("p") or {})]
        return float(sum(vals) / len(vals)) if len(vals) > 50 else None
    except Exception:
        return None


def _extend_with_hist(dates: list[date], prices: dict[str, np.ndarray],
                      brent_rows, eur_rows):
    """Añade días posteriores a la serie oficial con las medias de los volcados."""
    last_official = dates[-1].isoformat()
    files = sorted(HIST_DIR.glob("*.json.gz"))
    extra_days: list[date] = []
    tail: dict[str, list[float]] = {f: [] for f in FUELS}
    for path in files:
        iso = path.name[:10]
        if iso <= last_official:
            continue
        means = {f: _mean_from_file(path, f) for f in FUELS}
        if means["g95e5"] is None and means["gasoleo-a"] is None:
            continue
        extra_days.append(date.fromisoformat(iso))
        for f in FUELS:
            tail[f].append(means[f] if means[f] is not None else np.nan)
    if not extra_days:
        b = _ffill_pairs(dates, brent_rows)
        e = _ffill_pairs(dates, eur_rows)
        return dates, prices, b, e
    prev_files = [p for p in files if p.name[:10] == last_official]
    out_prices = {}
    for f, arr in prices.items():
        if f not in tail or not np.isfinite(tail[f]).any():
            out_prices[f] = np.concatenate([arr, np.repeat(arr[-1], len(extra_days))])
            continue
        scale = 1.0
        if prev_files:
            m0 = _mean_from_file(prev_files[0], f)
            if m0:
                scale = float(arr[-1]) / m0
        tv = np.asarray(tail[f], dtype=float)
        if not np.isfinite(tv).all():
            good = np.isfinite(tv)
            tv = np.interp(np.arange(len(tv)), np.flatnonzero(good), tv[good])
        out_prices[f] = np.concatenate([arr, tv * scale])
    b = _ffill_pairs(dates, brent_rows)
    e = _ffill_pairs(dates, eur_rows)
    b = np.concatenate([b, np.repeat(b[-1], len(extra_days))])
    e = np.concatenate([e, np.repeat(e[-1], len(extra_days))])
    return dates + extra_days, out_prices, b, e


@lru_cache(maxsize=4)
def _national_series_cached(sig: int):
    path = DATA / "serie_nacional.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    brent_rows = load_fred_csv("DCOILBRENTEU")
    eur_rows = load_fred_csv("DEXUSEU")
    sm = sources._series_map(payload)
    all_dates = sorted({d for pts in sm.values() for d, _ in pts})
    dates = [date.fromisoformat(d) for d in all_dates]
    prices = {code: sources._ffill(dates, sm[code]) for code in FUELS if code in sm}
    return _extend_with_hist(dates, prices, brent_rows, eur_rows)


def national_series(fuel: str):
    """(fechas, precios, brent, eurusd) del nacional hasta el último volcado."""
    path = DATA / "serie_nacional.json"
    mtime = int(path.stat().st_mtime) if path.exists() else 0
    hist_n = len(list(HIST_DIR.glob("*.json.gz")))
    dates, prices, b, e = _national_series_cached(mtime * 100000 + hist_n)
    return dates, prices[fuel], b, e


def _cfg(fuel: str, h: int) -> dict:
    try:
        cfg = json.loads((DATA / "model_config.json").read_text(encoding="utf-8"))
        best = (cfg.get("best") or {}).get(fuel, {}).get(str(h))
        if best:
            stack = best.get("stack") or [{
                "family": best.get("family", "delta"),
                "lam": best.get("lam", 10.0),
                "weight": 1.0,
            }]
            return {"set": best.get("set") or "S5", "stack": stack}
    except Exception:
        pass
    return dict(DEFAULT_SPEC)


def _widths(stack: list[dict]) -> list[float]:
    ws = [float(c.get("weight", 1.0)) for c in stack]
    total = sum(ws)
    return [w / total for w in ws] if total > 0 else [1.0 / len(ws)] * len(ws)


def _build(fuel: str, h: int):
    dates, p, b, e = national_series(fuel)
    dash = features.SETS.get(_cfg(fuel, h)["set"], features.SETS["S3"])
    cols = [features.ALL_FEATURES.index(n) for n in dash]
    X, y, idx, base = features.build(p, b, e, dates, h, features.ALL_FEATURES)
    return dates, p, b, e, X[:, cols], y, idx, base, _cfg(fuel, h)


def historical(fuel: str, h: int, eval_origins: int = 430) -> dict:
    """Cambio previsto para cada día de origen, fuera de muestra."""
    dates, p, b, e, Xi, y, idx, base, spec = _build(fuel, h)
    stack = spec["stack"]
    comps = {f"m{i}": c for i, c in enumerate(stack)}
    drift_eval = (p[idx] - p[idx - 28]) * (h / 28.0)
    extra = {name: drift_eval for name, c in comps.items() if c["family"] == "deriva"}
    preds, actual, bases = model.walk_forward_multi(
        comps, Xi, y, idx, base, eval_days=eval_origins,
        refit=REFIT_EVERY, extra=extra)
    ws = _widths(stack)
    blended = sum(w * preds[name] for w, name in zip(ws, comps))
    changes = {}
    for i, pr, ba in zip(idx[len(idx) - len(blended):], blended, bases):
        changes[dates[int(i)].isoformat()] = round(float(pr - ba), 5)
    ae = np.abs(blended - actual)
    if len(ae):
        met = {
            "n": int(len(ae)),
            "mae": round(float(ae.mean()), 5),
            "hit2": round(float((ae <= 0.020001).mean() * 100), 1),
            "hit1": round(float((ae <= 0.010001).mean() * 100), 1),
            "naive_mae": round(float(np.abs(bases - actual).mean()), 5),
        }
    else:
        met = {}
    return {"changes": changes, "metrics": met, "eval_origins": int(eval_origins)}


def latest(fuel: str, h: int) -> dict:
    """Previsión nacional de hoy (último dato conocido) para el plazo h."""
    dates, p, b, e, Xi, y, idx, base, spec = _build(fuel, h)
    stack = spec["stack"]
    fits = {}
    for name, c in {f"m{i}": x for i, x in enumerate(stack)}.items():
        if c["family"] != "deriva":
            fits[name] = model.Fitter(c["family"], float(c.get("lam", 10.0)),
                                      float(c.get("weight", 0.5)),
                                      float(c.get("halflife", 0.0))).fit(Xi, y, base)
    xnow_all = features.row_now(p, b, e, dates, features.ALL_FEATURES)
    dash = features.SETS.get(spec["set"], features.SETS["S3"])
    cols = [features.ALL_FEATURES.index(n) for n in dash]
    xnow = xnow_all[cols]
    now = float(p[-1])
    drift_now = (now - float(p[-29])) * (h / 28.0)
    total = 0.0
    for w, c in zip(_widths(stack), stack):
        if c["family"] == "deriva":
            val = now + drift_now
        else:
            name = f"m{stack.index(c)}"
            val = float(fits[name].predict(xnow, [now])[0])
        total += w * val
    return {"date": dates[-1].isoformat(), "base": round(now, 4),
            "yhat": round(total, 4), "change": round(total - now, 5)}


def build_file(eval_origins: int = 430) -> dict:
    out = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "fuels": {}}
    for fuel in FUELS:
        out["fuels"][fuel] = {}
        for h in HORIZONS:
            hist = historical(fuel, h, eval_origins=eval_origins)
            out["fuels"][fuel][str(h)] = {
                "changes": hist["changes"],
                "metrics": hist["metrics"],
                "latest": latest(fuel, h),
            }
    FILE.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")),
                    encoding="utf-8")
    return out


def load_file() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def history_for(fuel: str, h: int) -> dict[str, float]:
    data = load_file()
    try:
        return data["fuels"][fuel][str(h)]["changes"]
    except Exception:
        return {}


def latest_for(fuel: str, h: int) -> float:
    """Cambio previsto nacional de hoy; usa el guardado y, si falta, lo calcula."""
    data = load_file()
    try:
        return float(data["fuels"][fuel][str(h)]["latest"]["change"])
    except Exception:
        return float(latest(fuel, h)["change"])


def refresh_latest() -> dict:
    """Recalcula solo las previsiones de hoy y conserva la historia."""
    data = load_file()
    if not data.get("fuels"):
        return build_file()
    for fuel in FUELS:
        for h in HORIZONS:
            key = str(h)
            try:
                data["fuels"].setdefault(fuel, {}).setdefault(key, {})["latest"] = latest(fuel, h)
            except Exception:
                continue
    data["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    FILE.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")),
                    encoding="utf-8")
    return data


if __name__ == "__main__":
    out = build_file()
    for fuel in FUELS:
        for h in HORIZONS:
            b = out["fuels"][fuel][str(h)]
            print(fuel, h, "d · MAE", b["metrics"].get("mae"), "±2c",
                  b["metrics"].get("hit2"), "· hoy", b["latest"]["change"])
