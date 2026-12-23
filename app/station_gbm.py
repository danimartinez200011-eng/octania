"""Predicción de cada gasolinera con el modelo de árboles (LightGBM).

El modelo guardado en `data/station_gbm/` da dos cosas para cada estación:
  - una corrección propia sobre la previsión nacional (ancla);
  - las probabilidades de que el precio baje, se quede igual o suba.

Si falta LightGBM o algún modelo, la app sigue usando el modelo anterior
(`station_model.apply`). Nada de esto rompe la web.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import date
from pathlib import Path

import numpy as np

from . import station_model, zone_anchor
from .config import DATA
from .station_features import (CATEGORICAL, FEATURES, SEG_INDEX, StationFeatures,
                               load_fred_csv)

MODEL_DIR = DATA / "station_gbm"
META_PATH = MODEL_DIR / "meta.json"
HORIZONS = (1, 2, 3, 7, 14)
MAX_ADJ = 0.035
STEP = 5e-4

_LOCK = threading.RLock()
_META: dict = {"mtime": None, "data": None}
_BOOSTERS: dict[tuple, object] = {}
_LIVE: dict[str, dict] = {}
_WARNED = False


def _meta() -> dict | None:
    """Metadatos de los modelos guardados (se recargan si cambia el fichero)."""
    try:
        mt = META_PATH.stat().st_mtime
    except OSError:
        return None
    with _LOCK:
        if _META["mtime"] != mt:
            try:
                _META["data"] = json.loads(META_PATH.read_text(encoding="utf-8"))
            except Exception:
                return None
            _META["mtime"] = mt
            _LIVE.clear()
        return _META["data"]


def _model_info(fuel: str, h: int) -> dict | None:
    meta = _meta()
    if not meta:
        return None
    info = ((meta.get("models") or {}).get(fuel) or {}).get(str(h))
    if not info or not info.get("reg_file") or not info.get("cls_file"):
        return None
    if not (MODEL_DIR / info["reg_file"]).exists() or not (MODEL_DIR / info["cls_file"]).exists():
        return None
    return info


def ready(fuel: str, horizon: int) -> bool:
    """¿Hay modelo nuevo para este carburante y plazo?"""
    try:
        import lightgbm  # noqa: F401
    except Exception:
        global _WARNED
        if not _WARNED:
            _WARNED = True
            print("station_gbm: LightGBM no está instalado; se usa el modelo anterior",
                  flush=True)
        return False
    return _model_info(fuel, int(horizon)) is not None


def clear_cache() -> None:
    """Olvida las variables calculadas (tras actualizar precios o ancla)."""
    with _LOCK:
        _LIVE.clear()


def _boosters(fuel: str, h: int) -> tuple[object, object] | None:
    info = _model_info(fuel, h)
    if not info:
        return None
    key = (fuel, h)
    with _LOCK:
        hit = _BOOSTERS.get(key)
    if hit is not None:
        return hit
    try:
        import lightgbm as lgb
        reg = lgb.Booster(model_file=str(MODEL_DIR / info["reg_file"]))
        cls = lgb.Booster(model_file=str(MODEL_DIR / info["cls_file"]))
    except Exception as exc:
        print(f"station_gbm: no se pudo cargar el modelo {fuel} {h}d: {exc}",
              flush=True)
        return None
    with _LOCK:
        _BOOSTERS[key] = (reg, cls)
    return reg, cls


def _build_live(fuel: str) -> dict | None:
    """Variables del día de hoy para todas las estaciones de un carburante."""
    meta = _meta()
    if not meta:
        return None
    # Vía rápida: si es el mismo día y el ancla no ha cambiado, no se relee
    # el histórico de 91 volcados ni se recalculan las variables.
    try:
        anchor_mt = (DATA / "zone_anchor.json").stat().st_mtime
    except OSError:
        anchor_mt = 0.0
    stamp = (date.today().isoformat(), round(anchor_mt, 3), meta.get("updated"))
    with _LOCK:
        hit = _LIVE.get(fuel)
        if hit and hit.get("stamp") == stamp:
            return hit
    table = station_model.table_for(fuel)
    if table is None or table.n < 8:
        return None
    latest = {h: zone_anchor.latest_for(fuel, h) for h in HORIZONS}
    key = (fuel, table.dates[-1], table.n, tuple(round(latest[h], 6) for h in HORIZONS))
    with _LOCK:
        hit = _LIVE.get(fuel)
        if hit and hit["key"] == key:
            hit["stamp"] = stamp
            return hit
    sids = table.sids
    S, T = len(sids), table.n
    P = np.full((S, T), np.nan, dtype=np.float32)
    prov = np.zeros(S, dtype=np.int32)
    ccaa = np.zeros(S, dtype=np.int32)
    brand = np.zeros(S, dtype=np.int32)
    segment = np.zeros(S, dtype=np.int32)
    brands = list(meta.get("brands") or [])
    bmap = {name: i for i, name in enumerate(brands)}
    default_brand = bmap.get("Independiente", bmap.get("INDEPENDIENTE", 0))
    smap = dict(meta.get("segment") or SEG_INDEX)
    for j, sid in enumerate(sids):
        row = table.rows[sid]
        vals = row["p"]
        for i, v in enumerate(vals):
            if v is not None:
                P[j, i] = v
        try:
            prov[j] = int(row.get("prov") or 0)
        except (TypeError, ValueError):
            prov[j] = 0
        try:
            ccaa[j] = int(row.get("ccaa") or 0)
        except (TypeError, ValueError):
            ccaa[j] = 0
        brand[j] = bmap.get(row.get("brand"), default_brand)
        segment[j] = int(smap.get(row.get("segment"), 4))
    anchors = {h: zone_anchor.history_for(fuel, h) for h in HORIZONS}
    brent = load_fred_csv("DCOILBRENTEU")
    eur = load_fred_csv("DEXUSEU")
    try:
        sf = StationFeatures(P, table.dates, sids, prov, ccaa, brand, segment,
                             table.coords, brent_rows=brent, eur_rows=eur,
                             anchors=anchors, anchor_latest=latest)
    except Exception as exc:
        print(f"station_gbm: no se pudieron calcular las variables de {fuel}: {exc}",
              flush=True)
        return None
    live = {
        "key": key, "fuel": fuel, "table": table, "sf": sf,
        "sindex": table.sindex, "x": {}, "pred": {}, "meta": meta,
        "latest": latest, "built": time.time(), "stamp": stamp,
    }
    with _LOCK:
        _LIVE[fuel] = live
    return live


def _calibrated_probs(probs: np.ndarray, calibration: list[dict] | None) -> np.ndarray:
    """Ajusta la confianza del clasificador a su acierto medido.

    El clasificador de árboles da probabilidades muy extremas a 7 y 14 días
    (99 % de confianza) cuando en la prueba su acierto real en esos casos es
    mucho menor. Se usa la tabla de calibración medida fuera de muestra
    (confianza media -> acierto real de cada tramo), con ajuste monótono, para
    que un 99 % no se muestre como certeza.
    """
    pts = []
    for b in calibration or []:
        try:
            c = float(b["confidence"]) / 100.0
            a = float(b["accuracy"]) / 100.0
            w = float(b.get("n_pct") or 1.0)
        except (KeyError, TypeError, ValueError):
            continue
        if 0.0 < c < 1.0 and 0.0 < a < 1.0 and w > 0:
            pts.append((c, a, w))
    if not pts:
        return probs
    pts.sort()
    # Regresión isotónica (PAVA): a más confianza, igual o más acierto.
    blocks: list[list[float]] = []
    for c, a, w in pts:
        blocks.append([c * w, a * w, w])
        while len(blocks) >= 2 and (blocks[-2][1] / blocks[-2][2]
                                    > blocks[-1][1] / blocks[-1][2]):
            b2 = blocks.pop()
            b1 = blocks.pop()
            blocks.append([b1[0] + b2[0], b1[1] + b2[1], b1[2] + b2[2]])
    xs = [b[0] / b[2] for b in blocks]
    ys = [min(0.97, max(1.0 / 3.0, b[1] / b[2])) for b in blocks]
    p = np.clip(np.asarray(probs, dtype=np.float64), 1e-9, 1.0)
    p = p / p.sum(axis=1, keepdims=True)
    n = p.shape[0]
    idx = np.arange(n)
    imax = np.argmax(p, axis=1)
    pmax = p[idx, imax]
    c2 = np.clip(np.interp(pmax, xs, ys), 1.0 / 3.0, 0.97)
    ratio = (1.0 - c2) / np.maximum(1.0 - pmax, 1e-9)
    out = p * ratio[:, None]
    out[idx, imax] = c2
    out = np.clip(out, 0.01, 0.99)
    return out / out.sum(axis=1, keepdims=True)


def _predict_arrays(live: dict, h: int) -> dict | None:
    """Corrección propia y probabilidades de todas las estaciones para un plazo."""
    hit = live["pred"].get(h)
    if hit is not None:
        return hit
    info = _model_info(live["fuel"], h)
    if not info:
        return None
    boosters = _boosters(live["fuel"], h)
    if boosters is None:
        return None
    reg, cls = boosters
    sf: StationFeatures = live["sf"]
    last = sf.T - 1
    X = live["x"].get(h)
    if X is None:
        X = sf.matrix_at(last, h)
        live["x"][h] = X
    try:
        resid = np.asarray(reg.predict(X), dtype=np.float64).reshape(-1)
        raw = np.asarray(cls.predict(X), dtype=np.float64)
    except Exception as exc:
        print(f"station_gbm: error al predecir {live['fuel']} {h}d: {exc}", flush=True)
        return None
    if raw.ndim == 1:
        raw = np.column_stack([1 - raw, raw])
    raw = np.clip(raw, 1e-6, 1.0)
    raw = raw / raw.sum(axis=1, keepdims=True)
    anchor = float(sf.anchor_at(h, last))
    dead = float((live["meta"].get("dead_zone") or {}).get(str(h), 0.002))
    beta = float(info.get("beta") or 0.0)
    probs = raw
    if beta > 0:
        z = beta * max(-6.0, min(6.0, anchor / max(dead, 1e-4)))
        logp = np.log(np.clip(raw, 1e-9, 1.0))
        logp[:, 2] += max(z, 0.0)
        logp[:, 0] += max(-z, 0.0)
        logp -= logp.max(axis=1, keepdims=True)
        p = np.exp(logp)
        probs = p / p.sum(axis=1, keepdims=True)
    # La confianza bruta del clasificador se ajusta a su acierto medido.
    probs = _calibrated_probs(probs, (info.get("classes") or {}).get("calibration"))
    # Nunca 100 % ni 0 %: una estimación no es una certeza.
    probs = np.clip(probs, 0.01, 0.99)
    probs = probs / probs.sum(axis=1, keepdims=True)
    # Precio esperado: media ponderada de las tres opciones con el tamaño
    # medio real de cada cambio (366 días). Varía estación a estación.
    sizes = ((((live.get("meta") or {}).get("move_sizes") or {})
              .get(live["fuel"]) or {}).get(str(h)) or {})
    m_down = float(sizes.get("down") or 0.02)
    m_up = float(sizes.get("up") or 0.02)
    exp_change = probs[:, 0] * (-m_down) + probs[:, 2] * m_up
    choice = str((info.get("metrics") or {}).get("strategy") or "w100")
    mt = re.match(r"w(\d+)(?:_z(\d+))?", choice)
    w = (int(mt.group(1)) / 100.0) if mt else 1.0
    thr = (int(mt.group(2)) / 10000.0) if (mt and mt.group(2)) else 0.0
    delta = anchor + w * resid
    if thr > 0:
        delta = np.where(np.abs(delta) < thr, 0.0, delta)
    delta = np.clip(delta, -0.25, 0.25)
    out = {
        "resid": resid, "delta": delta, "probs": probs, "anchor": anchor,
        "exp_change": exp_change, "strategy": choice, "w": w, "thr": thr,
        "beta": beta, "info": info, "m_down": m_down, "m_up": m_up,
    }
    live["pred"][h] = out
    return out


def _fallback_row(r: dict, change: float, h: int) -> None:
    adj = max(-MAX_ADJ, min(MAX_ADJ, 0.25 * float(r.get("gap_prov", 0.0))))
    pred = max(0.3, float(r["price"]) + change + adj)
    r["adj"] = round(adj, 4)
    r["pred"] = round(pred, 4)
    width = 0.015 if h <= 1 else (0.024 if h <= 3 else (0.040 if h <= 7 else 0.060))
    r["pred_lo"] = round(max(0.3, pred - width), 3)
    r["pred_hi"] = round(pred + width, 3)
    r["band_width"] = round(r["pred_hi"] - r["pred_lo"], 3)
    r["confidence"] = 70
    r["confidence_label"] = "Media"
    r["pred_change"] = round(pred - r["price"], 4)
    r["pred_pct"] = round((pred / r["price"] - 1) * 100, 2)
    r["direction"] = "sube" if r["pred_change"] > 0.003 else ("baja" if r["pred_change"] < -0.003 else "igual")
    r["pred_expected"] = r["pred"]
    r["expected_change"] = r["pred_change"]
    r["expected_pct"] = r["pred_pct"]
    r["scenario_down"] = None
    r["scenario_stay"] = round(float(r["price"]), 4)
    r["scenario_up"] = None
    r["anchor"] = None
    r["resid_part"] = None
    r["prob_down"] = r["prob_stay"] = r["prob_up"] = None
    r["recommendation"] = {
        "action": "reposta" if r["direction"] == "sube" else ("espera" if r["direction"] == "baja" else "igual"),
        "label": "Reposta hoy" if r["direction"] == "sube" else ("Espera si puedes" if r["direction"] == "baja" else "Se queda igual"),
        "text": "Sin probabilidades: no hay modelo nuevo para esta estación.",
    }


def apply(fuel: str, horizon: int, change: float, rows: list[dict]) -> dict | None:
    """Pone a cada gasolinera su previsión y sus probabilidades (baja/igual/sube).

    Devuelve el resumen del modelo para la API, o None si hay que usar el
    modelo anterior como respaldo.
    """
    h = int(horizon)
    if not ready(fuel, h):
        return None
    live = _build_live(fuel)
    if live is None:
        return None
    arr = _predict_arrays(live, h)
    if arr is None:
        return None
    info = arr["info"]
    band = info.get("band") or {}
    q05 = float(band.get("q05", -0.02))
    q95 = float(band.get("q95", 0.02))
    probs = arr["probs"]
    delta_arr = arr["delta"]
    m_down = float(arr.get("m_down") or 0.02)
    m_up = float(arr.get("m_up") or 0.02)
    sindex = live["sindex"]
    table = live["table"]
    usado = 0
    for r in rows:
        j = sindex.get(r["id"])
        if j is None or r.get("price") is None:
            _fallback_row(r, change, h)
            continue
        p_down, p_stay, p_up = (float(x) * 100.0 for x in probs[j])
        delta = float(delta_arr[j])
        price = float(r["price"])
        pred = max(0.3, price + delta)
        adj = max(-MAX_ADJ, min(MAX_ADJ, delta - change))
        r["adj"] = round(adj, 4)
        r["pred"] = round(pred, 4)
        r["pred_lo"] = round(max(0.3, pred + q05), 3)
        r["pred_hi"] = round(pred + q95, 3)
        r["band_width"] = round(r["pred_hi"] - r["pred_lo"], 3)
        r["pred_change"] = round(pred - price, 4)
        r["pred_pct"] = round((pred / price - 1) * 100, 2)
        exp_change = float(arr["exp_change"][j])
        pred_expected = max(0.3, price + exp_change)
        r["expected_change"] = round(exp_change, 4)
        r["pred_expected"] = round(pred_expected, 4)
        r["expected_pct"] = round((pred_expected / price - 1) * 100, 2)
        r["scenario_down"] = round(max(0.3, price - m_down), 4)
        r["scenario_stay"] = round(price, 4)
        r["scenario_up"] = round(price + m_up, 4)
        r["anchor"] = round(float(arr["anchor"]), 5)
        r["resid_part"] = round(float(arr["resid"][j]) * float(arr["w"]), 5)
        r["prob_down"] = round(p_down, 1)
        r["prob_stay"] = round(p_stay, 1)
        r["prob_up"] = round(p_up, 1)
        best = int(np.argmax((p_down, p_stay, p_up)))
        conf = round(max(p_down, p_stay, p_up))
        r["confidence"] = conf
        r["confidence_label"] = "Alta" if conf >= 85 else ("Media" if conf >= 65 else "Baja")
        exp_txt = f"{abs(exp_change):.3f}".replace(".", ",")
        saving_txt = f"{abs(exp_change) * 50:.2f}".replace(".", ",")
        if best == 2:
            r["direction"] = "sube"
            r["recommendation"] = {
                "action": "reposta", "label": "Reposta hoy",
                "text": f"Probabilidad de subida {r['prob_up']:.0f} %. Precio esperado: "
                        f"+{exp_txt} €/L ({saving_txt} € en 50 L). Si puedes, llena hoy.",
            }
        elif best == 0:
            r["direction"] = "baja"
            r["recommendation"] = {
                "action": "espera", "label": "Espera si puedes",
                "text": f"Probabilidad de bajada {r['prob_down']:.0f} %. Precio esperado: "
                        f"{exp_txt} €/L menos ({saving_txt} € en 50 L). Si puedes, "
                        "reposta más adelante.",
            }
        else:
            r["direction"] = "igual"
            r["recommendation"] = {
                "action": "igual", "label": "Se queda igual",
                "text": f"Probabilidad de que se quede igual {r['prob_stay']:.0f} %. "
                        f"Cambio esperado: {exp_txt} €/L; el precio se queda igual; no hay prisa.",
            }
        seg = table.rows.get(r["id"]) or {}
        r["brand"] = seg.get("brand") or r.get("brand") or "Independiente"
        r["segment"] = seg.get("segment") or r.get("segment") or "independiente"
        r["model"] = "gbm"
        usado += 1
    metrics = info.get("metrics") or {}
    classes = info.get("classes") or {}
    high = next((b for b in (classes.get("calibration") or [])
                 if str(b.get("bin", "")).startswith("85")), {})
    pcs = classes.get("per_class") or {}
    base_maj = classes.get("base_majority_pct")
    if base_maj is None and pcs:
        base_maj = max((v.get("actual_pct") or 0) for v in pcs.values())
    return {
        "con_modelo": usado > 0,
        "estaciones_con_modelo": usado,
        "modelo_dias": live["sf"].T,
        "modelo": "LightGBM (árboles) con ancla nacional",
        "features": len(FEATURES),
        "hit2": metrics.get("hit2"),
        "hit_exact": metrics.get("hit_exact"),
        "hit1": metrics.get("hit1"),
        "mae": metrics.get("mae"),
        "mae_naive": metrics.get("naive_mae"),
        "accuracy3": classes.get("accuracy3"),
        "base_stay": classes.get("base_stay_pct"),
        "base_majority": base_maj,
        "mayority_class": classes.get("majority_class"),
        "alta_conf_accuracy": high.get("accuracy"),
        "alta_conf_pct": high.get("n_pct"),
        "strategy": arr["strategy"],
        "beta": arr["beta"],
        "banda_q05": round(q05, 5),
        "banda_q95": round(q95, 5),
        "banda_cobertura": band.get("coverage_pct"),
        "banda_metodo": band.get("method"),
        "entrenado_hasta": info.get("trained_until"),
        "filas_entrenamiento": info.get("rows"),
        "actualizado": (live["meta"] or {}).get("updated"),
        "probabilidades": True,
    }


def live_table(fuel: str):
    """Tabla de históricos ya cargada para este carburante (si existe)."""
    with _LOCK:
        hit = _LIVE.get(fuel)
        return hit["table"] if hit else None


def warm(fuel: str | None = None) -> None:
    """Precalcula en segundo plano las variables y predicciones de hoy."""
    fuels = (fuel,) if fuel else ("g95e5", "gasoleo-a")
    for f in fuels:
        try:
            live = _build_live(f)
            if live is None:
                continue
            for h in HORIZONS:
                if _model_info(f, h):
                    _predict_arrays(live, h)
        except Exception:
            continue
