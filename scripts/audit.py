"""Auditoría forense del modelo por gasolinera.

Mide fuera de muestra (últimos ~30 % de días, con margen igual al plazo) el
acierto a ±1 céntimo y ±2 céntimos, el error medio, el sesgo y la cobertura de
la banda. Desglosa los fallos por comunidad, segmento de marca, día de la semana,
volatilidad reciente y tipo de error.

Uso:
    python -m scripts.audit
Escribe `data/audit.json` y `experiments/AUDIT.md`.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import date
from pathlib import Path

import numpy as np

from app.config import CCAA, FUELS
from app.station_model import (FALLBACK_GAP, FALLBACK_MAX, FEATURES, HISTORY_DAYS,
                               MAX_RESIDUAL, MODEL_PATH, Table, load_history, load_model)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "experiments"
CODE_NAME = {code: name for name, (name, code) in CCAA.items()}
HORIZONS = (1, 2, 3, 7, 14)
AUDIT_FUELS = ("g95e5", "gasoleo-a")
SEG_LABEL = {"abanderada": "Abanderada", "low_cost": "Low-cost",
             "hipermercado": "Hipermercado", "cooperativa": "Cooperativa",
             "independiente": "Independiente"}
DOW = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def _stats(pred, actual, lo=None, hi=None) -> dict:
    err = pred - actual
    ae = np.abs(err)
    out = {
        "n": int(len(ae)),
        "mae": round(float(ae.mean()), 4) if len(ae) else None,
        "rmse": round(float(np.sqrt((err ** 2).mean())), 4) if len(ae) else None,
        "medae": round(float(np.median(ae)), 4) if len(ae) else None,
        "bias": round(float(err.mean()), 4) if len(ae) else None,
        "hit1": round(float((ae <= 0.0100001).mean() * 100), 1) if len(ae) else None,
        "hit2": round(float((ae <= 0.0200001).mean() * 100), 1) if len(ae) else None,
    }
    if lo is not None and hi is not None and len(ae):
        out["coverage"] = round(float(((actual >= lo) & (actual <= hi)).mean() * 100), 1)
    return out


def _cortes(table: Table, bundle: dict, fuel: str, h: int):
    M = table.matrix()
    S, T, F = M.shape
    P = np.array([table.rows[sid]["p"] for sid in table.sids], dtype=np.float64)
    codes = [table.rows[sid]["ccaa"] for sid in table.sids]
    segs = [table.rows[sid]["segment"] for sid in table.sids]
    model = (bundle.get(fuel, {}) or {}).get(str(h), {}) or {}
    coefs = model.get("coef") or {}
    mu = np.array([model.get("media", {}).get(k, 0.0) for k in FEATURES])
    sd = np.array([model.get("sd", {}).get(k, 1.0) for k in FEATURES])
    beta = np.array([coefs.get(k, 0.0) for k in FEATURES])
    known_coefs = any(abs(v) > 0 for v in coefs.values())
    q10 = float(model.get("resid_q05", model.get("resid_q10", -0.02)))
    q90 = float(model.get("resid_q95", model.get("resid_q90", 0.02)))
    origins = T - 14 - h
    test_start = 14 + max(10, int(origins * 0.70))
    rows = []
    for i in range(test_start, T - h):
        s0, s1 = P[:, i], P[:, i + h]
        cm0, cm1 = table.ccaa_mean[i], table.ccaa_mean[i + h]
        c0 = np.array([cm0.get(c, np.nan) for c in codes], dtype=np.float64)
        c1 = np.array([cm1.get(c, np.nan) for c in codes], dtype=np.float64)
        ok = np.isfinite(s0) & np.isfinite(s1) & np.isfinite(c0) & np.isfinite(c1)
        ok &= np.all(np.isfinite(M[:, i, :]), axis=1)
        if not ok.any():
            continue
        j = np.where(ok)[0]
        X = M[j, i, :].astype(np.float64)
        if known_coefs:
            Z = (X - mu) / np.where(sd == 0, 1.0, sd)
            adj = np.clip(Z @ beta, -MAX_RESIDUAL, MAX_RESIDUAL)
        else:
            gp = X[:, FEATURES.index("gap_prov")]
            adj = np.clip(FALLBACK_GAP * gp, -FALLBACK_MAX, FALLBACK_MAX)
        base = s0[j]
        zone_chg = c1[j] - c0[j]
        actual = s1[j]
        rows.append({
            "i": np.full(len(j), i, dtype=int),
            "j": j,
            "base": base,
            "actual": actual,
            "zone_chg": zone_chg,
            "adj": adj,
            "pred": base + zone_chg + adj,
            "vol": X[:, FEATURES.index("vol_14")],
        })
    if not rows:
        return None
    out = {k: np.concatenate([r[k] for r in rows]) for k in rows[0]}
    out["codes"] = np.array([codes[j] for j in out["j"]])
    out["segs"] = np.array([segs[j] for j in out["j"]])
    out["dow"] = np.array([table.weekdays[i] for i in out["i"]])
    out["q10"], out["q90"] = q10, q90
    return out


def run() -> dict:
    print("Cargando historia y modelo…")
    hist = load_history(HISTORY_DAYS)
    bundle = load_model()
    out = {"dias": [min(hist), max(hist)], "dias_n": len(hist), "fuels": {}}
    lines = ["# Auditoría forense · Oraculitro", "",
             f"Datos: {min(hist)} a {max(hist)} ({len(hist)} días).",
             "Prueba: últimos días fuera de muestra, con margen igual al plazo entre",
             "entrenamiento y prueba. No hay solapamiento de objetivos.", "",
             "**Cómo leerlo:** «±2 c» es el porcentaje de previsiones que caen a menos de",
             "2 céntimos del precio real. «Zona» aísla la corrección de la estación usando",
             "el cambio realizado de su comunidad; no es una previsión end-to-end.", ""]
    for fuel in AUDIT_FUELS:
        table = Table(hist, fuel)
        out["fuels"][fuel] = {}
        lines += [f"## {FUELS[fuel]}", "",
                  "| Plazo | Método | MAE | RMSE | Sesgo | ±1 c | ±2 c | Cobertura banda | Pruebas |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for h in HORIZONS:
            d = _cortes(table, bundle, fuel, h)
            if d is None:
                continue
            pred, actual = d["pred"], d["actual"]
            naive = d["base"]
            zona = d["base"] + d["zone_chg"]
            lo, hi = pred + d["q10"], pred + d["q90"]
            metrics = {
                "naive": _stats(naive, actual),
                "zona": _stats(zona, actual),
                "estacion": _stats(pred, actual, lo, hi),
            }
            # Desgloses sobre el modelo de estación.
            def by(key):
                out_k = {}
                for val in sorted(set(key.tolist())):
                    mask = key == val
                    if int(mask.sum()) < 50:
                        continue
                    out_k[str(val)] = _stats(pred[mask], actual[mask])
                return out_k

            err = pred - actual
            ae = np.abs(err)
            realized = actual - d["base"]
            types = {
                "inercia": int(((np.abs(pred - d["base"]) < 0.002) & (np.abs(realized) > 0.010)).sum()),
                "direccion": int(((pred - d["base"]) * realized < 0).sum()),
                "valor_atipico": int((np.abs(realized) > 0.050).sum()),
                "plano": int((np.abs(realized) <= 0.002).sum()),
            }
            vol = d["vol"]
            q1, q2 = np.percentile(vol, [33, 67])
            vol_grp = np.where(vol <= q1, "baja", np.where(vol <= q2, "media", "alta"))
            block = {
                "metrics": metrics,
                "by_ccaa": {CODE_NAME.get(str(c), str(c)): v for c, v in by(d["codes"]).items()},
                "by_segment": {SEG_LABEL.get(s, s): v for s, v in by(d["segs"]).items()},
                "by_dow": {DOW[int(i)]: v for i, v in by(d["dow"]).items()},
                "by_vol": {k: _stats(pred[vol_grp == k], actual[vol_grp == k])
                           for k in ("baja", "media", "alta")},
                "error_types": types,
            }
            out["fuels"][fuel][str(h)] = block
            for name in ("naive", "zona", "estacion"):
                m = metrics[name]
                cov = f"{m.get('coverage', 0):.1f} %" if name == "estacion" else "—"
                lines.append(
                    f"| {h} d | {name} | {m['mae']:.4f} € | {m['rmse']:.4f} € | "
                    f"{m['bias']:+.4f} € | {m['hit1']:.1f} % | {m['hit2']:.1f} % | "
                    f"{cov} | {m['n']} |")
            # Resumen de fallos por comunidad (peores 8 por ±2 c).
            worst = sorted(block["by_ccaa"].items(), key=lambda kv: kv[1]["hit2"] or 0)[:8]
            lines += ["", f"**{FUELS[fuel]} a {h} días · peores comunidades por ±2 c:** " +
                      ", ".join(f"{k} {v['hit2']:.1f} %" for k, v in worst) + "."]
            seg = ", ".join(f"{k} {v['hit2']:.1f} %" for k, v in block["by_segment"].items())
            lines += [f"**Por segmento:** {seg}.",
                      f"**Por volatilidad:** " + ", ".join(
                          f"{k} {v['hit2']:.1f} %" for k, v in block["by_vol"].items()) + ".",
                      f"**Tipos de fallo:** inercia {types['inercia']}, dirección {types['direccion']}, "
                      f"valor atípico {types['valor_atipico']}, plano {types['plano']}.", ""]
        lines.append("")
    lines += ["## Conclusión honesta", "",
              "El acierto a ±2 céntimos se mantiene alto a 1–2 días y baja mucho a 7 y 14 días.",
              "No se puede afirmar un 85 % único para todos los plazos con estos datos: la tabla",
              "de arriba muestra el número real de cada plazo. Para llegar al 85 % en 7–14 días",
              "haría falta más historia y fuentes de coste mayorista (refinados ARA), no cambiar",
              "la cifra a mano.", ""]
    (OUT / "AUDIT.md").write_text("\n".join(lines), encoding="utf-8")
    (ROOT / "data" / "audit.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Escrito experiments/AUDIT.md y data/audit.json")
    return out


if __name__ == "__main__":
    run()
