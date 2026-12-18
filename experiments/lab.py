"""Laboratorio de experimentos.

Compara familias de modelos, conjuntos de variables y regularizaciones con
validación caminante, guarda todos los resultados y elige la mejor configuración
para cada combustible y plazo.

Uso:
    python -m experiments.lab            # ejecuta y escribe resultados
    python -m experiments.lab --report   # solo reescribe el informe
"""
from __future__ import annotations

import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import features, model, sources  # noqa: E402
from app.config import DATA, DEAD_ZONE, FUELS, HORIZONS  # noqa: E402

LAB_DIR = Path(__file__).resolve().parent
RESULTS_JSON = DATA / "experiments.json"
CONFIG_JSON = DATA / "model_config.json"
REPORT = LAB_DIR / "RESULTS.md"

SETS = ["S1", "S2", "S3", "S4", "S5"]
LAMBDAS = [1.0, 10.0, 60.0]
REFS = [7, 28]
COMPONENTS = ("delta", "level", "hub")
HALFLIFE = 365.0  # días: el modelo reciente olvida la mitad cada año
ENS_WEIGHT = 0.4


def column_sets() -> dict[str, list[int]]:
    idx = {n: i for i, n in enumerate(features.ALL_FEATURES)}
    return {s: [idx[n] for n in features.SETS[s]] for s in SETS}


def drift_baseline(p, h):
    """Referencia tonta: seguir la tendencia de las últimas 4 semanas."""
    n = len(p)
    rows = [i for i in range(120, n - h)]
    pred = np.asarray([p[i] + (p[i] - p[i - 28]) * (h / 28.0) for i in rows])
    actual = np.asarray([p[i + h] for i in rows])
    base = np.asarray([p[i] for i in rows])
    return model.metrics(pred, actual, base)


def persistence_baseline(p, h):
    n = len(p)
    rows = [i for i in range(120, n - h)]
    base = np.asarray([p[i] for i in rows])
    actual = np.asarray([p[i + h] for i in rows])
    return model.metrics(base, actual, base)


def select_best(rows: list[dict]) -> dict:
    """Elige la configuración ganadora por combustible y plazo.

    Criterio: mínimo error medio, descartando configuraciones con la banda
    descalibrada (cobertura fuera del 5 % alrededor del 90 %).
    """
    best: dict[str, dict[str, dict]] = {}
    for fuel in {r["fuel"] for r in rows}:
        best[fuel] = {}
        for h in sorted({r["horizon"] for r in rows if r["fuel"] == fuel}):
            cand = [r for r in rows if r["fuel"] == fuel and r["horizon"] == h]
            ok = [r for r in cand if 84 <= r["coverage"] <= 96] or cand
            win = min(ok, key=lambda r: (r["mae"], -r["direction"]))
            weights = win.get("weights") or {"delta": 1.0}
            stack = [
                {"family": "delta" if name == "reciente" else name,
                 "lam": win["lam"], "weight": float(w),
                 "halflife": HALFLIFE if name == "reciente" else 0.0}
                for name, w in weights.items() if w > 0
            ] or [{"family": "delta", "lam": win["lam"], "weight": 1.0,
                  "halflife": 0.0}]
            best[fuel][str(h)] = {
                "set": win["set"], "family": "mezcla", "lam": win["lam"],
                "refit": int(win.get("refit", 28)), "stack": stack,
                "weight": ENS_WEIGHT,
                "blend": win["blend"], "mae": win["mae"], "mape": win["mape"],
                "direction": win["direction"], "coverage": win["coverage"],
                "direction3": win.get("direction3"),
                "selective": win.get("selective"),
            }
    return best


def run() -> dict:
    t0 = time.time()
    payload = sources.load_series("nacional", None)
    brent = sources.load_fred("DCOILBRENTEU")
    eur = sources.load_fred("DEXUSEU")
    al = sources.augment(sources.align(payload, brent, eur), sources.load_current())
    names = features.ALL_FEATURES
    cols = column_sets()

    rows: list[dict] = []
    for fuel in FUELS:
        if fuel not in al["prices"]:
            continue
        p = al["prices"][fuel]
        for h in HORIZONS:
            X, y, idx, base = features.build(p, al["brent"], al["eurusd"], al["dates"], h, names)
            if len(X) < 400:
                continue
            base_metrics = persistence_baseline(p, h)
            drift_metrics = drift_baseline(p, h)
            drift = (p[idx] - p[idx - 28]) * (h / 28.0)
            for s in SETS:
                Xi = X[:, cols[s]]
                for lam in LAMBDAS:
                    specs = {c: {"family": c, "lam": lam} for c in COMPONENTS}
                    specs["reciente"] = {"family": "delta", "lam": lam,
                                         "halflife": HALFLIFE}
                    for refit in REFS:
                        m, w, weights = model.evaluate_stack(
                            specs, Xi, y, idx, base, refit=refit,
                            extra={"deriva": drift}, dead=DEAD_ZONE.get(h, 5e-4))
                        if not m:
                            continue
                        rows.append({
                            "fuel": fuel, "horizon": h, "set": s, "family": "mezcla",
                            "lam": lam, "refit": refit, "weights": weights,
                            "blend": round(w, 2),
                            "mae": m["mae"], "mape": m["mape"],
                            "direction": m["direction_acc"],
                            "direction3": m["direction3"],
                            "selective": m["selective"]["accuracy"],
                            "coverage": m["coverage90"],
                            "skill": m["skill_vs_naive"], "n": m["n"],
                            "naive_mae": base_metrics["mae"],
                            "drift_mae": drift_metrics["mae"],
                        })
                        print(f"{fuel:16s} h={h:2d} {s} lam={lam:5.1f} refit={refit:2d} "
                              f"{weights} mae={m['mae']:.4f} dir={m['direction_acc']:5.1f} "
                              f"cov={m['coverage90']:5.1f}", flush=True)

    best = select_best(rows)

    out = {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_until": al["dates"][-1].isoformat(),
        "seconds": round(time.time() - t0, 1),
        "configs": len(rows),
        "rows": rows,
        "best": best,
    }
    DATA.mkdir(exist_ok=True)
    RESULTS_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    CONFIG_JSON.write_text(json.dumps({"created_at": out["created_at"], "best": best},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
    write_report(out)
    print(f"\n{len(rows)} configuraciones en {out['seconds']}s -> {RESULTS_JSON}")
    return out


def write_report(out: dict) -> None:
    rows = out["rows"]
    lines = [
        "# Resultados del laboratorio",
        "",
        f"Generado: {out['created_at']}  ·  datos hasta {out['data_until']}  ·  "
        f"{out['configs']} configuraciones  ·  {out['seconds']} s",
        "",
        "Validación caminante sobre 730 días. En cada día el modelo solo usa datos",
        "anteriores. La columna *mejora* compara con suponer que el precio no cambia.",
        "",
        "## Mejor configuración por combustible y plazo",
        "",
        "| Combustible | Plazo | Variables | Pesos | Reajuste | Mezcla | Error medio | MAPE | Dirección | Con “igual” | Si se moja | Banda 90 % |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for fuel, by_h in out["best"].items():
        for h, c in by_h.items():
            ws = " · ".join(f"{s['family']} {s['weight']:.1f}" for s in c["stack"])
            d3 = c.get("direction3")
            sel = c.get("selective")
            lines.append(
                f"| {FUELS.get(fuel, fuel)} | {h} d | {c['set']} | {ws} | "
                f"{c.get('refit', 28)} d | {c['blend']:.2f} | {c['mae']:.4f} € | "
                f"{c['mape']:.2f} % | {c['direction']:.1f} % | "
                f"{d3:.1f} % | {sel:.1f} % | {c['coverage']:.1f} % |"
                if d3 is not None and sel is not None else
                f"| {FUELS.get(fuel, fuel)} | {h} d | {c['set']} | {ws} | "
                f"{c.get('refit', 28)} d | {c['blend']:.2f} | {c['mae']:.4f} € | "
                f"{c['mape']:.2f} % | {c['direction']:.1f} % | — | — | {c['coverage']:.1f} % |"
            )

    for fuel in FUELS:
        sub = [r for r in rows if r["fuel"] == fuel]
        if not sub:
            continue
        lines += ["", f"## {FUELS[fuel]}", "",
                  "| Plazo | Config | Error | Dirección | Banda | Mejora vs “igual” |",
                  "| --- | --- | --- | --- | --- | --- |"]
        for h in HORIZONS:
            cand = sorted([r for r in sub if r["horizon"] == h], key=lambda r: r["mae"])[:5]
            for r in cand:
                lines.append(
                    f"| {h} d | {r['set']} λ={r['lam']:.0f} reajuste {r.get('refit', 28)} d | "
                    f"{r['mae']:.4f} € | {r['direction']:.1f} % | "
                    f"{r['coverage']:.1f} % | {r['skill']:+.1f} % |"
                )
        lines.append("")

    REPORT.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    if "--report" in sys.argv and RESULTS_JSON.exists():
        write_report(json.loads(RESULTS_JSON.read_text(encoding="utf-8")))
    else:
        run()
