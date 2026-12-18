"""Batería de pruebas del listón de dirección.

Para cada combustible y plazo:
  - hace predicciones fuera de muestra (validación caminante, 730 días);
  - parte esos días en 5 ventanas seguidas;
  - en cada ventana calibra el corte con los días ANTERIORES y solo después
    mide el acierto dentro de la ventana;
  - remuestrea los días con dirección para dar un margen de error (5-95 %).

Escribe `data/validation.json` y `experiments/VALIDATION.md`.

Uso:
    python scripts/validate.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import features, model, sources  # noqa: E402
from app.config import DATA, FUELS, GATE_TARGET, HORIZONS  # noqa: E402

WINDOWS = 5
BOOT = 1000
MIN_COVER = 0.05  # una ventana necesita mojarse al menos un 5 % para contar


def load_config() -> dict:
    return json.loads((DATA / "model_config.json").read_text(encoding="utf-8"))["best"]


def predictions(fuel: str, h: int, al: dict, cfg: dict):
    p = al["prices"][fuel]
    X, y, idx, base = features.build(p, al["brent"], al["eurusd"], al["dates"], h,
                                     features.ALL_FEATURES)
    spec = cfg[fuel][str(h)]
    cols = [features.ALL_FEATURES.index(n) for n in features.SETS[spec["set"]]]
    comps = {f"m{i}": c for i, c in enumerate(spec["stack"])}
    drift = (p[idx] - p[idx - 28]) * (h / 28.0)
    extra = {n: drift for n, c in comps.items() if c["family"] == "deriva"}
    preds, actual, bases = model.walk_forward_multi(comps, X[:, cols], y, idx, base,
                                                    refit=spec["refit"], extra=extra)
    _, stacked = model.stack_best(preds, actual, bases)
    _, blended = model.blend_best(stacked, actual, bases)
    return blended, actual, bases


def bootstrap_ci(hit: np.ndarray, rng: np.random.Generator) -> tuple[float, float]:
    n = len(hit)
    if n < 10:
        return (float("nan"), float("nan"))
    means = np.array([hit[rng.integers(0, n, n)].mean() for _ in range(BOOT)]) * 100
    return float(np.percentile(means, 5)), float(np.percentile(means, 95))


def main() -> int:
    payload = sources.load_series("nacional", None)
    al = sources.augment(sources.align(payload, sources.load_fred("DCOILBRENTEU"),
                                      sources.load_fred("DEXUSEU")), sources.load_current())
    cfg = load_config()
    rng = np.random.default_rng(2024)

    rows, total_win, total_pass = [], 0, 0
    for h in HORIZONS:
        for fuel in FUELS:
            pred, actual, base = predictions(fuel, h, al, cfg)
            size = np.abs(pred - base)
            hit = np.sign(pred - base) == np.sign(actual - base)
            n = len(hit)
            cuts, accs, covs, wins = [], [], [], []
            step = n // WINDOWS
            for w in range(WINDOWS):
                a, b = w * step, (w + 1) * step if w < WINDOWS - 1 else n
                g = model.gate(pred[:a], actual[:a], base[:a], target=GATE_TARGET)
                if not g or a < 90:
                    continue
                cut = g["cut"]
                mask = size[a:b] >= cut
                cov = float(mask.mean()) * 100
                acc = float(hit[a:b][mask].mean()) * 100 if mask.any() else float("nan")
                ok = bool(cov >= MIN_COVER * 100 and acc >= GATE_TARGET * 100)
                wins.append({"window": w + 1, "cut": cut, "coverage": round(cov, 1),
                             "accuracy": round(acc, 1), "pass": ok})
                total_win += 1
                total_pass += int(ok)
            full = model.gate(pred, actual, base, target=GATE_TARGET)
            mask = size >= full["cut"]
            lo, hi = bootstrap_ci(hit[mask], rng)
            cuts.append(full["cut"])
            accs.append(full["accuracy"])
            covs.append(full["coverage_pct"])
            rows.append({
                "fuel": fuel, "horizon": h, "cut": full["cut"],
                "accuracy": full["accuracy"], "coverage": full["coverage_pct"],
                "ci": [round(lo, 1), round(hi, 1)], "met": full["met"],
                "windows": wins, "window_pass": sum(1 for w in wins if w["pass"]),
                "window_n": len(wins),
            })
            print(f"{fuel:16s} {h:2d}d  corte {full['cut']:.4f}  acierto {full['accuracy']:5.1f} % "
                  f"(IC {lo:.1f}-{hi:.1f})  se moja {full['coverage_pct']:5.1f} %  "
                  f"ventanas {sum(1 for w in wins if w['pass'])}/{len(wins)}", flush=True)

    out = {
        "target": GATE_TARGET * 100,
        "windows": WINDOWS,
        "bootstrap": BOOT,
        "checks_passed": total_pass,
        "checks_total": total_win,
        "rows": rows,
    }
    (DATA / "validation.json").write_text(json.dumps(out, ensure_ascii=False, indent=1),
                                          encoding="utf-8")

    lines = [
        "# Batería de pruebas del listón",
        "",
        f"Listón buscado: **{out['target']:.0f} %**. Ventanas: {WINDOWS} por combustible y plazo.",
        f"Cada ventana calibra su corte con los días anteriores y se mide después.",
        f"Comprobaciones superadas: **{total_pass} de {total_win}**.",
        "",
        "| Combustible | Plazo | Corte | Acierto | Margen 5-95 % | Se moja | Ventanas ≥84 % |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| {FUELS[r['fuel']]} | {r['horizon']} d | {r['cut']:.4f} € | "
            f"{r['accuracy']:.1f} % | {r['ci'][0]:.1f}-{r['ci'][1]:.1f} % | "
            f"{r['coverage']:.1f} % | {r['window_pass']}/{r['window_n']} |")
    lines += [
        "",
        "Una ventana cuenta como superada si acierta el 84 % o más mojándose en al",
        "menos el 5 % de sus días.",
    ]
    (Path("experiments") / "VALIDATION.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nComprobaciones superadas: {total_pass} de {total_win}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
