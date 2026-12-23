"""Modelos y validación caminante.

Familias sobre la misma base ridge:
  - level : predice el precio futuro directamente
  - delta : predice el cambio de precio (más estable)
  - ens   : mezcla de las dos
  - hub   : como delta, pero con pérdida robusta (menos peso a días raros)
  - stack : mezcla con pesos elegidos en la validación
"""
from __future__ import annotations

import numpy as np

from .config import (DEAD_ZONE, EVAL_DAYS, GATE_MIN_COVERAGE, GATE_TARGET,
                     REFIT_EVERY, SELECTIVE_COVERAGE)


def _decay_weights(n: int, halflife: float) -> np.ndarray:
    """Peso de cada día: los recientes pesan más si hay semivida."""
    if not halflife:
        return np.ones(n)
    age = np.arange(n - 1, -1, -1, dtype=float)
    return np.power(0.5, age / float(halflife))


class Ridge:
    def __init__(self, lam: float = 1.0, halflife: float = 0.0):
        self.lam = float(lam)
        self.halflife = float(halflife)

    def fit(self, X: np.ndarray, y: np.ndarray) -> "Ridge":
        v = _decay_weights(len(y), self.halflife)
        v = v / v.sum()
        self.mu = (X * v[:, None]).sum(axis=0)
        self.sd = np.sqrt(((X - self.mu) ** 2 * v[:, None]).sum(axis=0))
        self.sd[self.sd < 1e-9] = 1.0
        Z = (X - self.mu) / self.sd
        self.y0 = float((y * v).sum())
        A = Z.T @ (Z * v[:, None]) + self.lam * np.eye(Z.shape[1])
        self.w = np.linalg.solve(A, Z.T @ (v * (y - self.y0)))
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        Z = (np.atleast_2d(X) - self.mu) / self.sd
        return Z @ self.w + self.y0


class HuberRidge(Ridge):
    """Ridge robusto: los días raros pesan menos. Se ajusta por rondas."""

    def __init__(self, lam: float = 1.0, c: float = 1.345, rounds: int = 4,
                 halflife: float = 0.0):
        super().__init__(lam, halflife)
        self.c = float(c) if c > 0 else 1.345
        self.rounds = int(rounds)

    def fit(self, X: np.ndarray, y: np.ndarray) -> "HuberRidge":
        base = _decay_weights(len(y), self.halflife)
        base = base / base.sum()
        self.mu = (X * base[:, None]).sum(axis=0)
        self.sd = np.sqrt(((X - self.mu) ** 2 * base[:, None]).sum(axis=0))
        self.sd[self.sd < 1e-9] = 1.0
        Z = (X - self.mu) / self.sd
        self.y0 = float(np.median(y))
        A = Z.T @ (Z * base[:, None]) + self.lam * np.eye(Z.shape[1])
        w = np.linalg.solve(A, Z.T @ (base * (y - self.y0)))
        for _ in range(self.rounds):
            r = y - self.y0 - Z @ w
            mad = float(np.median(np.abs(r - np.median(r))))
            scale = 1.4826 * mad + 1e-9
            u = np.abs(r) / (self.c * scale)
            wt = base * np.where(u <= 1.0, 1.0, 1.0 / np.maximum(u, 1e-9))
            A = Z.T @ (Z * wt[:, None]) + self.lam * np.eye(Z.shape[1])
            w = np.linalg.solve(A, Z.T @ (wt * (y - self.y0)))
        self.w = w
        return self


class Fitter:
    """Modelo listo para usar según una especificación."""

    def __init__(self, family: str = "delta", lam: float = 10.0, weight: float = 0.5,
                 halflife: float = 0.0):
        self.family = family
        self.lam = float(lam)
        self.weight = float(weight)
        self.halflife = float(halflife)

    def fit(self, X, y, base) -> "Fitter":
        self.level = Ridge(self.lam, self.halflife).fit(X, y)
        if self.family != "level":
            if self.family == "hub":
                self.delta = HuberRidge(lam=self.lam, halflife=self.halflife).fit(
                    X, y - base)
            else:
                self.delta = Ridge(self.lam, self.halflife).fit(X, y - base)
        return self

    def predict(self, X, base) -> np.ndarray:
        base = np.asarray(base, dtype=float)
        if self.family == "level":
            return self.level.predict(X)
        delta = base + self.delta.predict(X)
        if self.family in ("delta", "hub"):
            return delta
        return self.weight * self.level.predict(X) + (1 - self.weight) * delta

    def contributions(self, x_now) -> np.ndarray:
        z = (np.asarray(x_now, dtype=float) - self.level.mu) / self.level.sd
        return z * self.level.w


def _fold_limits(n: int, eval_days: int, refit: int):
    """Trozos de días en los que el modelo se mantiene fijo."""
    k = max(60, n - eval_days)
    while k < n:
        yield k, min(k + refit, n)
        k += refit


def walk_forward(spec: dict, X, y, idx, base, eval_days: int = EVAL_DAYS,
                 refit: int = REFIT_EVERY):
    """Predicciones fuera de muestra. Nunca ve el futuro de su propio día."""
    n = len(idx)
    if n < 120:
        return np.array([]), np.array([]), np.array([]), np.array([])
    preds, actual, positions, bases = [], [], [], []
    for k, stop in _fold_limits(n, eval_days, refit):
        if k < 120:
            continue
        m = Fitter(spec.get("family", "delta"), spec.get("lam", 10.0),
                   spec.get("weight", 0.5), spec.get("halflife", 0.0)).fit(
            X[:k], y[:k], base[:k])
        preds.extend(m.predict(X[k:stop], base[k:stop]).tolist())
        actual.extend(y[k:stop].tolist())
        positions.extend(idx[k:stop].tolist())
        bases.extend(base[k:stop].tolist())
    return (np.asarray(preds), np.asarray(actual),
            np.asarray(positions), np.asarray(bases))


def walk_forward_multi(specs: dict[str, dict], X, y, idx, base,
                       eval_days: int = EVAL_DAYS, refit: int = REFIT_EVERY,
                       extra: dict[str, np.ndarray] | None = None):
    """Igual que walk_forward, pero predice varios modelos en cada tramo.

    `extra` son predicciones ya hechas (por ejemplo, la deriva de 4 semanas).
    """
    n = len(idx)
    if n < 120:
        return {}, np.array([]), np.array([])
    # "deriva" no se entrena: su previsión llega ya hecha en `extra`.
    trained = {n: s for n, s in specs.items() if s.get("family") != "deriva"}
    preds: dict[str, list[float]] = {name: [] for name in specs}
    for name in extra or {}:
        preds.setdefault(name, [])
    actual, bases = [], []
    for k, stop in _fold_limits(n, eval_days, refit):
        if k < 120:
            continue
        fits = {
            name: Fitter(s.get("family", "delta"), s.get("lam", 10.0),
                         s.get("weight", 0.5), s.get("halflife", 0.0)).fit(
                X[:k], y[:k], base[:k])
            for name, s in trained.items()
        }
        for name, f in fits.items():
            preds[name].extend(f.predict(X[k:stop], base[k:stop]).tolist())
        for name, arr in (extra or {}).items():
            preds[name].extend((base[k:stop] + arr[k:stop]).tolist())
        actual.extend(y[k:stop].tolist())
        bases.extend(base[k:stop].tolist())
    return ({k: np.asarray(v) for k, v in preds.items()},
            np.asarray(actual), np.asarray(bases))


def _simplex(k: int, step: float = 0.2) -> list[tuple[float, ...]]:
    """Pesos que suman 1 para k modelos, en saltos de `step`."""
    units = int(round(1 / step))
    out: list[tuple[float, ...]] = []

    def rec(prefix: list[int], left: int, parts: int) -> None:
        if parts == 1:
            out.append(tuple(prefix + [left]))
            return
        for i in range(left + 1):
            rec(prefix + [i], left - i, parts - 1)

    rec([], units, k)
    return [tuple(w / units for w in t) for t in out]


def stack_best(preds: dict[str, np.ndarray], actual, base):
    """Elige los pesos de varios modelos buscando el menor error."""
    names = [n for n in preds if len(preds[n]) == len(actual)]
    if not names or len(actual) == 0:
        return {}, np.array([])
    best_w, best_mae = None, None
    for w in _simplex(len(names)):
        p = sum(wi * preds[n] for wi, n in zip(w, names))
        mae = float(np.mean(np.abs(p - actual)))
        if best_mae is None or mae < best_mae:
            best_w, best_mae = w, mae
    assert best_w is not None
    stacked = sum(wi * preds[n] for wi, n in zip(best_w, names))
    weights = {n: round(float(wi), 2) for n, wi in zip(names, best_w) if wi > 0}
    return weights, stacked


def evaluate_stack(specs: dict[str, dict], X, y, idx, base,
                   refit: int = REFIT_EVERY,
                   extra: dict[str, np.ndarray] | None = None,
                   dead: float = 5e-4,
                   coverage: float = SELECTIVE_COVERAGE) -> tuple[dict, float, dict]:
    """Camino completo para una mezcla: valida, pesa y mide."""
    preds, actual, bases = walk_forward_multi(specs, X, y, idx, base,
                                              refit=refit, extra=extra)
    if len(actual) == 0:
        return {}, 1.0, {}
    weights, stacked = stack_best(preds, actual, bases)
    w, blended = blend_best(stacked, actual, bases)
    m = metrics(blended, actual, bases, dead=dead, coverage=coverage)
    m["blend"] = round(w, 2)
    return m, w, weights


def blend_best(pred, actual, base):
    """Peso óptimo entre el modelo y "el precio no cambia"."""
    if len(pred) == 0:
        return 1.0, pred
    grid = np.arange(0.0, 1.0001, 0.05)
    maes = [float(np.mean(np.abs(w * pred + (1 - w) * base - actual))) for w in grid]
    w = float(grid[int(np.argmin(maes))])
    return w, w * pred + (1 - w) * base


def three_way(change, dead: float) -> np.ndarray:
    """Sube (1), baja (-1) o igual (0). Un cambio menor que `dead` es igual."""
    ch = np.asarray(change, dtype=float)
    return np.where(ch > dead, 1, np.where(ch < -dead, -1, 0))


def selective_accuracy(pred, actual, base, coverage: float = SELECTIVE_COVERAGE) -> dict:
    """Acierto solo en los días en que el modelo se moja.

    Se queda con el `coverage` de días con el cambio previsto más grande. No mira
    el resultado: solo el tamaño de lo que el modelo dice que va a cambiar.
    """
    pred = np.asarray(pred, dtype=float)
    if len(pred) == 0:
        return {}
    size = np.abs(pred - np.asarray(base, dtype=float))
    k = max(1, int(round(float(coverage) * len(pred))))
    order = np.argsort(-size)[:k]
    hit = np.sign(pred[order] - np.asarray(base)[order]) == np.sign(
        np.asarray(actual)[order] - np.asarray(base)[order])
    return {
        "coverage_pct": round(float(coverage) * 100),
        "accuracy": round(float(np.mean(hit) * 100), 1),
        "cut": round(float(size[order].min()), 4),
        "n": int(k),
    }


def _cut_for(pred, actual, base, target: float, min_coverage: float) -> tuple[float, float, float]:
    """Corte que deja el mayor número de días con acierto ≥ target."""
    size = np.abs(pred - base)
    hit = np.sign(pred - base) == np.sign(actual - base)
    n = len(size)
    order = np.argsort(-size)
    acum = np.cumsum(hit[order]) / np.arange(1, n + 1)
    lo = max(0, int(round(float(min_coverage) * n)) - 1)
    ok = np.where(acum[lo:] >= float(target))[0]
    j = lo + int(ok.max()) if len(ok) else lo + int(np.argmax(acum[lo:]))
    return float(size[order][j]), float(acum[j]), (j + 1) / n


def gate(pred, actual, base, target: float = GATE_TARGET,
         min_coverage: float = GATE_MIN_COVERAGE) -> dict:
    """Listón de dirección, calibrado en la primera mitad y medido en la segunda.

    El corte se elige con los días de la primera mitad. El acierto que se publica
    es el de la segunda mitad, que el corte no ha visto. Así el número no se
    premia a sí mismo.
    """
    pred = np.asarray(pred, dtype=float)
    actual = np.asarray(actual, dtype=float)
    base = np.asarray(base, dtype=float)
    n = len(pred)
    if n == 0:
        return {}
    if n >= 240:
        k = n // 2
        cut, _train_acc, _train_cov = _cut_for(pred[:k], actual[:k], base[:k],
                                              target, min_coverage)
        size = np.abs(pred[k:] - base[k:])
        hit = np.sign(pred[k:] - base[k:]) == np.sign(actual[k:] - base[k:])
        mask = size >= cut
        acc = float(hit[mask].mean()) * 100 if mask.any() else float("nan")
        cov = float(mask.mean()) * 100
        return {
            "cut": round(cut, 4),
            "accuracy": round(acc, 1),
            "coverage_pct": round(cov, 1),
            "target": round(float(target) * 100, 1),
            "met": bool(round(acc, 1) >= round(float(target) * 100, 1)),
            "n": int(mask.sum()),
            "test_n": n - k,
            "trained_on": "primera mitad, medido en la segunda",
        }
    cut, acc, cov = _cut_for(pred, actual, base, target, min_coverage)
    return {
        "cut": round(cut, 4),
        "accuracy": round(acc * 100, 1),
        "coverage_pct": round(cov * 100, 1),
        "target": round(float(target) * 100, 1),
        "met": bool(acc >= float(target)),
        "n": n,
        "test_n": n,
        "trained_on": "muestra pequeña: mismo tramo",
    }


def metrics(pred, actual, base, dead: float = 5e-4,
            coverage: float = SELECTIVE_COVERAGE) -> dict:
    if len(pred) == 0:
        return {}
    pred = np.asarray(pred, dtype=float)
    actual = np.asarray(actual, dtype=float)
    base = np.asarray(base, dtype=float)
    err = pred - actual
    mae = float(np.mean(np.abs(err)))
    naive = float(np.mean(np.abs(base - actual)))
    lo, hi = np.percentile(err, [5, 95])
    true3, pred3 = three_way(actual - base, dead), three_way(pred - base, dead)
    return {
        "mae": round(mae, 4),
        "mape": round(float(np.mean(np.abs(err) / np.maximum(actual, 1e-6)) * 100), 3),
        "direction_acc": round(float(np.mean(np.sign(pred - base) == np.sign(actual - base)) * 100), 1),
        "direction3": round(float(np.mean(pred3 == true3) * 100), 1),
        "dead_zone": float(dead),
        "flat_rate": round(float(np.mean(true3 == 0) * 100), 1),
        "selective": selective_accuracy(pred, actual, base, coverage),
        "gate": gate(pred, actual, base),
        "coverage90": round(float(np.mean((actual >= pred + lo) & (actual <= pred + hi)) * 100), 1),
        "hit1": round(float(np.mean(np.abs(err) <= 0.01) * 100), 1),
        "hit2": round(float(np.mean(np.abs(err) <= 0.02) * 100), 1),
        "naive_mae": round(naive, 4),
        "skill_vs_naive": round((1 - mae / naive) * 100, 1) if naive else None,
        "band_lo": float(lo),
        "band_hi": float(hi),
        "n": int(len(pred)),
    }


def evaluate(spec, X, y, idx, base, dead: float = 5e-4) -> tuple[dict, float, np.ndarray]:
    """Camino completo: predicción, mezcla con persistencia y métricas."""
    pred, actual, pos, bases = walk_forward(spec, X, y, idx, base)
    if len(pred) == 0:
        return {}, 1.0, pred
    w, blended = blend_best(pred, actual, bases)
    m = metrics(blended, actual, bases, dead=dead)
    m["blend"] = round(w, 2)
    return m, w, blended
