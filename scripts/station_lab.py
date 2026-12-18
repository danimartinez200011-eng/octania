"""Entrena y mide el modelo de cada gasolinera con los volcados diarios reales.

Para cada plazo y carburante ajusta una regresión ridge pequeña sobre las señales
propias de la estación y sus vecinas. El ajuste usa días anteriores y la prueba
días posteriores con un hueco igual al plazo: ninguna fila de entrenamiento puede
tener su objetivo dentro del tramo de prueba. Así se mide de verdad fuera de
muestra.

Escribe `data/station_model.json` (lo que usa la app) y `experiments/STATIONS.md`.
"""
from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

import numpy as np

from app.station_model import (FALLBACK_GAP, FALLBACK_MAX, FEATURES, HISTORY_DAYS,
                               MAX_RESIDUAL, MODEL_PATH, Table, load_history)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "experiments"
HORIZONS = (1, 2, 3, 7, 14)
FUELS = ("g95e5", "gasoleo-a")
LAMBDAS = (0.01, 0.1, 1.0, 10.0)


def _metrics(pred: np.ndarray, actual: np.ndarray) -> dict:
    err = pred - actual
    ae = np.abs(err)
    return {
        "mae": round(float(ae.mean()), 4),
        "rmse": round(float(np.sqrt((err ** 2).mean())), 4),
        "medae": round(float(np.median(ae)), 4),
        "bias": round(float(err.mean()), 4),
        "hit1": round(float((ae <= 0.0100001).mean() * 100), 1),
        "hit2": round(float((ae <= 0.0200001).mean() * 100), 1),
        "n": int(len(ae)),
    }


def dataset(table: Table, h: int):
    """Filas de la matriz: señales de la estación, objetivo y referencia de la zona."""
    M = table.matrix()
    S, T, F = M.shape
    if T <= 14 + h:
        return None
    P = np.array([table.rows[sid]["p"] for sid in table.sids], dtype=np.float64)
    codes = [table.rows[sid]["ccaa"] for sid in table.sids]
    # Corte temporal: el 70 % de los orígenes disponibles para entrenar.
    origins = T - 14 - h
    test_start = 14 + max(10, int(origins * 0.70))
    Xtr, ytr, Xte, yte, base_te = [], [], [], [], []
    for i in range(14, T - h):
        s0 = P[:, i]
        s1 = P[:, i + h]
        cm0, cm1 = table.ccaa_mean[i], table.ccaa_mean[i + h]
        c0 = np.array([cm0.get(c, np.nan) for c in codes], dtype=np.float64)
        c1 = np.array([cm1.get(c, np.nan) for c in codes], dtype=np.float64)
        ok = np.isfinite(s0) & np.isfinite(s1) & np.isfinite(c0) & np.isfinite(c1)
        ok &= np.all(np.isfinite(M[:, i, :]), axis=1)
        if not ok.any():
            continue
        X = M[ok, i, :].astype(np.float64)
        y = (s1[ok] - s0[ok]) - (c1[ok] - c0[ok])
        if i < test_start:
            # Embargo: el objetivo de una fila de entrenamiento debe quedar
            # estrictamente antes del primer origen de prueba.
            if i + h < test_start:
                Xtr.append(X)
                ytr.append(y)
        elif i >= test_start:
            Xte.append(X)
            yte.append(y)
            base_te.append(np.column_stack([
                s0[ok], c1[ok] - c0[ok], s1[ok],
                np.full(int(ok.sum()), i),
            ]))
    if not Xtr or not Xte:
        return None
    return (np.vstack(Xtr), np.concatenate(ytr),
            np.vstack(Xte), np.concatenate(yte), np.vstack(base_te),
            test_start, T)


def fit(X: np.ndarray, y: np.ndarray, lam: float):
    mu = X.mean(axis=0)
    sd = X.std(axis=0)
    sd[sd < 1e-9] = 1.0
    Z = (X - mu) / sd
    A = Z.T @ Z + lam * np.eye(Z.shape[1])
    b = Z.T @ y
    return {name: float(c) for name, c in zip(FEATURES, np.linalg.solve(A, b))}, mu, sd


def pred(X: np.ndarray, coef: dict, mu: np.ndarray, sd: np.ndarray) -> np.ndarray:
    Z = (X - mu) / sd
    beta = np.asarray([coef[k] for k in FEATURES])
    return Z @ beta


def run() -> dict:
    t0 = time.time()
    print("Cargando los volcados diarios del Ministerio…")
    hist = load_history(HISTORY_DAYS)
    dates = list(hist)
    print(f"{len(dates)} días: {dates[0]} … {dates[-1]}")
    if len(dates) < 35:
        raise SystemExit("Muy pocos días guardados para entrenar y probar sin solape.")

    bundle: dict = {
        "dias": dates,
        "features": FEATURES,
        "history_days": HISTORY_DAYS,
        "metodo": "corte temporal con embargo igual al plazo",
        "combustibles": {},
    }
    for fuel in FUELS:
        table = Table(hist, fuel)
        print(f"\n{fuel}: {len(table.rows)} estaciones · {table.n} días")
        bundle["combustibles"][fuel] = {}
        for h in HORIZONS:
            data = dataset(table, h)
            if data is None:
                print(f"  {h} d · sin filas suficientes")
                continue
            Xtr, ytr, Xte, yte, base, test_start, T = data
            # Validación interna para elegir lambda (sin tocar la prueba).
            ntr = len(Xtr)
            cut = int(ntr * 0.8)
            best = None
            for lam in LAMBDAS:
                coef, mu, sd = fit(Xtr[:cut], ytr[:cut], lam)
                err = float(np.mean(np.abs(pred(Xtr[cut:], coef, mu, sd) - ytr[cut:])))
                if best is None or err < best[0]:
                    best = (err, lam)
            lam = best[1]
            # Banda y decisión de usar la corrección se calibran con la validación
            # (último 20 % del entrenamiento), nunca con el tramo de prueba.
            coef_cal, mu_cal, sd_cal = fit(Xtr[:cut], ytr[:cut], lam)
            val_adj = np.clip(pred(Xtr[cut:], coef_cal, mu_cal, sd_cal),
                              -MAX_RESIDUAL, MAX_RESIDUAL)
            gp_idx = FEATURES.index("gap_prov")
            val_fallback = np.clip(FALLBACK_GAP * Xtr[cut:, gp_idx],
                                   -FALLBACK_MAX, FALLBACK_MAX)
            val_mae_sin = float(np.mean(np.abs(ytr[cut:])))
            val_mae_con = float(np.mean(np.abs(ytr[cut:] - val_adj)))
            val_hit_sin = float((np.abs(ytr[cut:]) <= 0.02).mean() * 100)
            val_hit_con = float((np.abs(ytr[cut:] - val_adj) <= 0.02).mean() * 100)
            use_correction = (val_mae_con < val_mae_sin) and (val_hit_con >= val_hit_sin)
            val_used = val_adj if use_correction else val_fallback
            q05, q95 = np.percentile(ytr[cut:] - val_used, [5, 95])
            coef, mu, sd = fit(Xtr, ytr, lam)
            if not use_correction:
                coef = {k: 0.0 for k in FEATURES}
                adj = np.clip(FALLBACK_GAP * Xte[:, gp_idx],
                              -FALLBACK_MAX, FALLBACK_MAX)
            else:
                adj = np.clip(pred(Xte, coef, mu, sd), -MAX_RESIDUAL, MAX_RESIDUAL)
            p0 = base[:, 0]
            zona_chg = base[:, 1]
            p1 = base[:, 2]
            zona = p0 + zona_chg
            est = zona + adj
            m_naive = _metrics(p0, p1)
            m_zona = _metrics(zona, p1)
            m_est = _metrics(est, p1)
            distinto = float(np.mean(np.abs(adj) > 1e-4))
            bundle["combustibles"][fuel][str(h)] = {
                "coef": coef,
                "media": {k: float(v) for k, v in zip(FEATURES, mu)},
                "sd": {k: float(v) for k, v in zip(FEATURES, sd)},
                "lam": lam,
                "resid_q05": round(float(q05), 4),
                "resid_q95": round(float(q95), 4),
                "n_train": int(len(Xtr)),
                "n_test": int(len(Xte)),
                "n": int(m_est["n"]),
                "mae_naive": m_naive["mae"],
                "mae_zona": m_zona["mae"],
                "mae_estacion": m_est["mae"],
                "rmse_estacion": m_est["rmse"],
                "bias_estacion": m_est["bias"],
                "hit1_naive": m_naive["hit1"],
                "hit1_zona": m_zona["hit1"],
                "hit1_estacion": m_est["hit1"],
                "hit2_naive": m_naive["hit2"],
                "hit2_zona": m_zona["hit2"],
                "hit2_estacion": m_est["hit2"],
                "cuota_distinta": round(distinto, 3),
                "test_start": int(test_start),
                "dias": int(T),
                "usa_correccion": bool(use_correction),
                "val_mae_sin": round(val_mae_sin, 5),
                "val_mae_con": round(val_mae_con, 5),
                "val_hit2_sin": round(val_hit_sin, 1),
                "val_hit2_con": round(val_hit_con, 1),
            }
            print(f"  {h:2d} d · λ={lam:g} · MAE sin cambio {m_naive['mae']:.4f} · "
                  f"zona {m_zona['mae']:.4f} · estación {m_est['mae']:.4f} · "
                  f"±2c {m_est['hit2']:.1f} % · {distinto * 100:.0f} % con corrección · "
                  f"{m_est['n']} pruebas", flush=True)

    MODEL_PATH.write_text(json.dumps(bundle, ensure_ascii=False, indent=1), encoding="utf-8")
    write_report(bundle, round(time.time() - t0, 1))
    return bundle


def write_report(bundle: dict, seconds: float = 0.0) -> None:
    lines = ["# Previsión por gasolinera · medida con datos reales", "",
             "Cada día el Ministerio publica los precios de las ~11.500 estaciones a las 23:59.",
             "Descargamos esos volcados y comparamos tres previsiones:", "",
             "1. **Sin cambio**: el precio de hoy.",
             "2. **Zona**: el precio de hoy más el cambio de su comunidad autónoma.",
             "3. **Estación**: lo anterior más la corrección propia de esa estación, sacada de su",
             "   hueco con la provincia, su comunidad, sus vecinas y las low-cost cercanas, su",
             "   último cambio, los días sin tocar el precio, su volatilidad y su marca.", "",
             "El modelo se ajusta con días anteriores y se prueba con los últimos días.",
             "Hay un hueco igual al plazo entre entrenamiento y prueba: ninguna fila de",
             "entrenamiento tiene su objetivo dentro del tramo de prueba.", "",
             f"Días usados: {bundle['dias'][0]} a {bundle['dias'][-1]} "
             f"({len(bundle['dias'])} días).", "",
             "**Aviso de método:** la columna Zona usa el cambio realizado de la comunidad",
             "como referencia para aislar la corrección de la estación. No es una previsión",
             "end-to-end. La auditoría de `scripts/audit.py` mide el conjunto completo.", ""]
    for fuel, block in bundle["combustibles"].items():
        lines += [f"## {fuel}", "",
                  "| Plazo | Modelo | MAE sin cambio | MAE zona | MAE estación | Acierto ±2c sin cambio | Acierto ±2c estación | Sesgo | Corrección propia | Pruebas |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for h, m in block.items():
            lines.append(
                f"| {h} d | ridge λ={m['lam']:g} | {m['mae_naive']:.4f} € | {m['mae_zona']:.4f} € | "
                f"{m['mae_estacion']:.4f} € | {m['hit2_naive']:.1f} % | "
                f"{m['hit2_estacion']:.1f} % | {m['bias_estacion']:+.4f} € | "
                f"{m['cuota_distinta'] * 100:.0f} % | {m['n']} |")
        lines.append("")
    lines += ["Error en euros por litro (MAE). Cuanto más bajo, mejor.",
              f"Entrenamiento ejecutado en {seconds} s.", ""]
    (OUT / "STATIONS.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    run()
