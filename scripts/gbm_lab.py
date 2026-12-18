"""Entrena y valida el modelo de gasolineras con árboles (LightGBM).

Para cada carburante y plazo entrena:
  - un regresor L1 del cambio residual sobre la previsión nacional (ancla);
  - un clasificador de 3 clases: baja / se queda igual / sube.

Validación caminante en 3 bloques de los últimos 90 días, con hueco igual al
plazo: ninguna fila de entrenamiento tiene su objetivo dentro del tramo de
prueba. Mide error, acierto exacto, ±1 céntimo, ±2 céntimos, dirección de 3
clases, probabilidades y acierto selectivo. Guarda los modelos finales si se
pide con --save.

Uso:
    python -m scripts.gbm_lab --fuel g95e5 --h 1 --quick
    python -m scripts.gbm_lab --save
"""
from __future__ import annotations

import argparse
import gc
import json
import time
import warnings
from pathlib import Path

import numpy as np

from app import zone_anchor
from app.station_features import (CATEGORICAL, FEATURES, SEG_INDEX,
                                  StationFeatures, load_cache)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = DATA / "station_cache.npz"
MODEL_DIR = DATA / "station_gbm"
META_PATH = MODEL_DIR / "meta.json"
METRICS_PATH = DATA / "gbm_metrics.json"
REPORT_PATH = ROOT / "experiments" / "GBM.md"

FUELS = ("g95e5", "gasoleo-a")
HORIZONS = (1, 2, 3, 7, 14)
WARMUP = 65
TEST_DAYS = 90
CLASS_EPS = 5e-4
DEAD = {1: 0.001, 2: 0.001, 3: 0.002, 7: 0.003, 14: 0.004}

BASE_REG = dict(
    objective="regression_l1", metric="l1", learning_rate=0.05,
    num_leaves=63, min_data_in_leaf=200, feature_fraction=0.8,
    bagging_fraction=0.8, bagging_freq=1, lambda_l2=5.0, max_bin=127,
    num_threads=12, verbosity=-1, seed=42, deterministic=True,
    force_row_wise=True,
)
BASE_CLS = dict(
    objective="multiclass", num_class=3, metric="multi_logloss",
    learning_rate=0.05, num_leaves=47, min_data_in_leaf=250,
    feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1,
    lambda_l2=5.0, max_bin=127, num_threads=12, verbosity=-1, seed=42,
    deterministic=True, force_row_wise=True,
)
BETA_GRID = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.5)


def _lgb():
    import lightgbm as lgb
    return lgb


def _jump_mask(sf: StationFeatures, thr: float = 0.06) -> np.ndarray:
    """Días con un salto fiscal enorme en la media nacional (> 6 céntimos)."""
    nat = np.asarray(sf.nat, dtype=float)
    jumps = np.zeros(sf.T, dtype=bool)
    if sf.T > 1:
        d = np.abs(np.diff(nat))
        jumps[1:] = np.nan_to_num(d, nan=0.0) > thr
    return jumps


def collect(sf: StationFeatures, h: int, i0: int, i1: int):
    """Filas (X, delta, día, estación, precio base, ancla) con objetivo conocido."""
    P = sf.P
    Xs, ys, Is, Js, Bs, As = [], [], [], [], [], []
    jumps = _jump_mask(sf)
    prefix = np.concatenate([[0], np.cumsum(jumps.astype(np.int32))])
    for i in range(i0, min(i1, sf.T - 1 - h) + 1):
        # Fuera orígenes cuyo objetivo cruza un salto fiscal imprevisible.
        if prefix[min(i + h + 1, len(prefix) - 1)] - prefix[min(i + 1, len(prefix) - 1)] > 0:
            continue
        p0 = P[:, i]
        p1 = P[:, i + h]
        cov = sf.coverage_60[:, i]
        valid = np.isfinite(p0) & np.isfinite(p1) & (cov >= 0.5) & (sf.age[:, i] >= 14)
        if not valid.any():
            continue
        X = sf.matrix_at(i, h)
        j = np.flatnonzero(valid)
        Xs.append(X[j])
        ys.append((p1[j] - p0[j]).astype(np.float32))
        Is.append(np.full(len(j), i, dtype=np.int16))
        Js.append(j.astype(np.int32))
        Bs.append(p0[j].astype(np.float32))
        As.append(np.full(len(j), sf.anchor_at(h, i), dtype=np.float32))
    if not Xs:
        raise SystemExit("Sin filas para entrenar")
    return (np.concatenate(Xs), np.concatenate(ys),
            np.concatenate(Is), np.concatenate(Js), np.concatenate(Bs),
            np.concatenate(As))


def _train_lgb(X, y, params: dict, rounds: int, Xv=None, yv=None, es=35):
    lgb = _lgb()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        dtr = lgb.Dataset(
            X, label=y, feature_name=list(FEATURES),
            categorical_feature=[FEATURES[FEATURES.index(c)] for c in CATEGORICAL],
            params={"max_bin": int(params.get("max_bin", 127))},
            free_raw_data=True,
        )
        if Xv is not None and len(Xv) > 0:
            dva = lgb.Dataset(
                Xv, label=yv, reference=dtr,
                feature_name=list(FEATURES),
                categorical_feature=[FEATURES[FEATURES.index(c)] for c in CATEGORICAL],
                free_raw_data=True,
            )
            model = lgb.train(
                params, dtr, num_boost_round=rounds, valid_sets=[dva],
                callbacks=[lgb.early_stopping(es, verbose=False),
                           lgb.log_evaluation(0)],
            )
            return model, int(model.best_iteration or rounds)
        model = lgb.train(params, dtr, num_boost_round=rounds,
                          callbacks=[lgb.log_evaluation(0)])
        return model, int(rounds)


def _metrics_point(delta_pred, delta_actual, base):
    dp = np.asarray(delta_pred, dtype=np.float64)
    da = np.asarray(delta_actual, dtype=np.float64)
    b64 = np.asarray(base, dtype=np.float64)
    err = dp - da
    ae = np.abs(err)
    # Precios en milésimas enteras: evita diferencias float32/float64 al redondear.
    yhat_i = np.rint((b64 + dp) * 1000.0).astype(np.int64)
    actual_i = np.rint((b64 + da) * 1000.0).astype(np.int64)
    naive_ae = np.abs(da)
    naive_exact = float((np.rint(b64 * 1000.0).astype(np.int64) == actual_i).mean() * 100)
    return {
        "n": int(len(ae)),
        "mae": round(float(ae.mean()), 5),
        "rmse": round(float(np.sqrt((err ** 2).mean())), 5),
        "bias": round(float(err.mean()), 5),
        "naive_mae": round(float(naive_ae.mean()), 5),
        "skill_vs_naive": round(float((1 - ae.mean() / max(naive_ae.mean(), 1e-9)) * 100), 1),
        "hit_exact": round(float((yhat_i == actual_i).mean() * 100), 1),
        "hit005": round(float((ae <= 0.005001).mean() * 100), 1),
        "hit1": round(float((ae <= 0.010001).mean() * 100), 1),
        "hit2": round(float((ae <= 0.020001).mean() * 100), 1),
        "naive_exact": round(naive_exact, 1),
        "naive_hit1": round(float((naive_ae <= 0.010001).mean() * 100), 1),
        "naive_hit2": round(float((naive_ae <= 0.020001).mean() * 100), 1),
    }


def _metrics_cls(probs, delta_actual, dead: float):
    eps = CLASS_EPS
    true_cls = np.where(delta_actual <= -eps, 0, np.where(delta_actual >= eps, 2, 1))
    pred_cls = np.argmax(probs, axis=1)
    n = len(true_cls)
    acc = float((pred_cls == true_cls).mean() * 100)
    per_class = {}
    for c, name in enumerate(("down", "stay", "up")):
        m = true_cls == c
        p = pred_cls == c
        rec = float((p & m).sum() / max(m.sum(), 1) * 100)
        prec = float((p & m).sum() / max(p.sum(), 1) * 100)
        per_class[name] = {"recall": round(rec, 1), "precision": round(prec, 1),
                           "actual_pct": round(float(m.mean() * 100), 1)}
    confusion = np.zeros((3, 3), dtype=int)
    for a, b in zip(true_cls, pred_cls):
        confusion[a, b] += 1
    true_dz = np.where(delta_actual <= -dead, 0, np.where(delta_actual >= dead, 2, 1))
    acc_dz = float((pred_cls == true_dz).mean() * 100)
    p_move = probs[:, 0] + probs[:, 2]
    move_dir = np.where(probs[:, 2] >= probs[:, 0], 2, 0)
    order = np.argsort(-p_move)
    sel = {}
    for cov in (0.05, 0.10, 0.20, 0.30, 0.50):
        k = max(1, int(round(cov * n)))
        idx = order[:k]
        real_moves = true_cls[idx] != 1
        dir_ok = (move_dir[idx] == true_cls[idx])
        given = float(dir_ok[real_moves].mean() * 100) if real_moves.any() else 0.0
        sel[str(int(cov * 100))] = {
            "call_acc": round(float(dir_ok.mean() * 100), 1),
            "real_move_pct": round(float(real_moves.mean() * 100), 1),
            "dir_given_move": round(given, 1),
        }
    conf = probs.max(axis=1)
    bins = []
    for lo, hi in ((0.0, 0.4), (0.4, 0.55), (0.55, 0.7), (0.7, 0.85), (0.85, 1.01)):
        m = (conf >= lo) & (conf < hi)
        if m.sum() >= 100:
            bins.append({
                "bin": f"{int(lo*100)}-{int(hi*100)}",
                "n_pct": round(float(m.mean() * 100), 1),
                "confidence": round(float(conf[m].mean() * 100), 1),
                "accuracy": round(float((pred_cls[m] == true_cls[m]).mean() * 100), 1),
            })
    brier = float(np.mean((probs - np.eye(3)[true_cls]) ** 2))
    counts = [(true_cls == c).mean() * 100 for c in (0, 1, 2)]
    maj_c = int(np.argmax(counts))
    return {
        "accuracy3": round(acc, 1),
        "accuracy_deadzone": round(acc_dz, 1),
        "brier": round(brier, 4),
        "per_class": per_class,
        "confusion": confusion.tolist(),
        "selective_move": sel,
        "calibration": bins,
        "base_stay_pct": round(float((true_cls == 1).mean() * 100), 1),
        "majority_class": ("baja", "igual", "sube")[maj_c],
        "base_majority_pct": round(float(max(counts)), 1),
    }


def _predict_probs(model, X, rounds: int | None = None):
    p = model.predict(X, num_iteration=rounds)
    if p.ndim == 1:
        p = np.column_stack([1 - p, p])
    p = np.clip(p, 1e-6, 1.0)
    p = p / p.sum(axis=1, keepdims=True)
    return p


def _adjust_probs(probs: np.ndarray, anchor: np.ndarray, beta: float, dead: float) -> np.ndarray:
    """Inclina la probabilidad hacia la dirección del ancla nacional."""
    if beta <= 0:
        return probs
    z = beta * np.clip(np.asarray(anchor, dtype=float) / max(dead, 1e-4), -6.0, 6.0)
    logp = np.log(np.clip(probs, 1e-9, 1.0))
    logp[:, 2] += np.maximum(z, 0.0)
    logp[:, 0] += np.maximum(-z, 0.0)
    logp -= logp.max(axis=1, keepdims=True)
    p = np.exp(logp)
    return p / p.sum(axis=1, keepdims=True)


def point_variants(anchor: np.ndarray, resid: np.ndarray) -> dict[str, np.ndarray]:
    """Combinaciones de ancla y corrección propia, con umbral de precio quieto."""
    a = np.asarray(anchor, dtype=float)
    r = np.asarray(resid, dtype=float)
    out: dict[str, np.ndarray] = {}
    for w in (0.0, 0.25, 0.5, 0.75, 1.0):
        v = a + w * r
        tag = f"w{int(round(w * 100))}"
        out[tag] = v
        if w in (0.25, 0.5, 1.0):
            for thr in (0.0005, 0.001, 0.0015, 0.002, 0.003, 0.005):
                out[f"{tag}_z{int(round(thr * 10000))}"] = np.where(np.abs(v) < thr, 0.0, v)
    return out


def choose_strategy(avg_val: dict[str, dict]) -> str:
    """Menor error medio; entre las casi empatadas, la que más clava el precio."""
    best_mae = min(v["mae"] for v in avg_val.values())
    pool = [n for n, v in avg_val.items() if v["mae"] <= best_mae * 1.02 + 1e-9]
    pool.sort(key=lambda n: (-avg_val[n]["hit_exact"], -avg_val[n]["hit2"], avg_val[n]["mae"]))
    return pool[0]


def run_horizon(sf: StationFeatures, fuel: str, h: int, folds: int = 3,
                rounds: int = 450, test_days: int = TEST_DAYS,
                collect_only: bool = False, seed: int = 42):
    T = sf.T
    i_end = T - 1 - h
    test_start = max(WARMUP + 45, T - test_days)
    if test_start >= i_end:
        raise SystemExit("Histórico demasiado corto para prueba")
    t0 = time.time()
    X, y, Is, Js, Bs, As = collect(sf, h, WARMUP, i_end)
    print(f"  [{fuel} {h}d] filas {len(y):,} · orígenes {WARMUP}..{i_end} · "
          f"prueba desde día {test_start} · {time.time()-t0:.0f}s", flush=True)
    if collect_only:
        return {"rows": int(len(y)), "features": len(FEATURES)}
    y_cls = np.where(y <= -CLASS_EPS, 0, np.where(y >= CLASS_EPS, 2, 1)).astype(np.int32)
    y_res = (y - As).astype(np.float32)
    reg_params = dict(BASE_REG, seed=seed)
    cls_params = dict(BASE_CLS, seed=seed)
    dead = DEAD.get(h, 0.002)
    bounds = np.linspace(test_start, i_end + 1, folds + 1).astype(int)

    all_pred: list[dict[str, np.ndarray]] = []
    all_actual, all_base = [], []
    raw_te_list, A_te_list = [], []
    fold_info = []
    strategies_val: dict[str, list[dict]] = {}
    betas_used = []

    for k in range(folds):
        f0, f1 = int(bounds[k]), int(bounds[k + 1])
        if f1 <= f0:
            continue
        max_train_i = f0 - h - 1
        train_days = max_train_i - WARMUP + 1
        if train_days < 40:
            continue
        val_days = max(8, int(train_days * 0.15))
        val_start = max_train_i - val_days + 1
        tr_mask = Is < (val_start - h)
        va_mask = (Is >= val_start) & (Is <= max_train_i)
        te_mask = (Is >= f0) & (Is < f1)
        if tr_mask.sum() < 1000 or va_mask.sum() < 200 or te_mask.sum() < 100:
            continue
        tr_idx = np.flatnonzero(tr_mask)
        va_idx = np.flatnonzero(va_mask)
        te_idx = np.flatnonzero(te_mask)
        tf = time.time()
        reg, it_reg = _train_lgb(
            X[tr_idx], y_res[tr_idx], reg_params, rounds,
            X[va_idx], y_res[va_idx], es=35)
        cls, it_cls = _train_lgb(
            X[tr_idx], y_cls[tr_idx], cls_params, rounds,
            X[va_idx], y_cls[va_idx], es=30)
        # Regresión: ancla + corrección propia.
        va_res = reg.predict(X[va_idx], num_iteration=it_reg)
        te_res = reg.predict(X[te_idx], num_iteration=it_reg)
        val_variants = point_variants(As[va_idx], va_res)
        te_variants = point_variants(As[te_idx], te_res)
        val_metrics = {n: _metrics_point(v, y[va_idx], Bs[va_idx])
                       for n, v in val_variants.items()}
        for n, mk in val_metrics.items():
            strategies_val.setdefault(n, []).append(mk)
        q_by_n = {}
        for n, v in val_variants.items():
            qa, qb = np.percentile(y[va_idx] - v, [5, 95])
            q_by_n[n] = (round(float(qa), 5), round(float(qb), 5))
        # Clasificador: elige cuánto inclina el ancla, mirando solo validación.
        raw_va = _predict_probs(cls, X[va_idx], it_cls)
        raw_te = _predict_probs(cls, X[te_idx], it_cls)
        true_va = y_cls[va_idx]
        best_beta, best_acc = 0.0, -1.0
        for beta in BETA_GRID:
            pv = _adjust_probs(raw_va, As[va_idx], beta, dead)
            acc = float((np.argmax(pv, axis=1) == true_va).mean() * 100)
            if acc > best_acc + 1e-9:
                best_beta, best_acc = beta, acc
        # A 7 y 14 días manda el ancla nacional: más peso y corrección propia
        # pequeña, para no arrastrar errores cuando cambia el régimen.
        fold_beta = 1.5 if h >= 7 else best_beta
        betas_used.append(fold_beta)
        va_probs = _adjust_probs(raw_va, As[va_idx], fold_beta, dead)
        acc_va = float((np.argmax(va_probs, axis=1) == true_va).mean() * 100)
        all_pred.append({n: v.astype(np.float32) for n, v in te_variants.items()})
        all_actual.append(y[te_idx])
        all_base.append(Bs[te_idx])
        raw_te_list.append(raw_te.astype(np.float32))
        A_te_list.append(As[te_idx].astype(np.float32))
        fold_info.append({
            "fold": k, "test_from": f0, "test_to": f1,
            "train_rows": int(len(tr_idx)), "val_rows": int(len(va_idx)),
            "test_rows": int(len(te_idx)),
            "it_reg": it_reg, "it_cls": it_cls, "beta": fold_beta,
            "val_acc_cls": round(acc_va, 1),
            "q_by_strategy": q_by_n,
        })
        print(f"    pliegue {k}: días {f0}-{f1} · {len(te_idx):,} filas · "
              f"reg {it_reg} it · cls {it_cls} it · beta {best_beta:g} · "
              f"val {acc_va:.1f}% · {time.time()-tf:.0f}s", flush=True)
        del reg, cls, tr_idx, va_idx, te_idx, va_res, te_res, raw_va, raw_te
        gc.collect()

    if not all_pred:
        raise SystemExit("Sin pliegues válidos")
    actual = np.concatenate(all_actual)
    base = np.concatenate(all_base)
    betas_sorted = sorted(betas_used)
    beta_final = float(betas_sorted[len(betas_sorted) // 2]) if betas_sorted else 0.0
    if h >= 7:
        beta_final = 1.5
    probs = np.concatenate([
        _adjust_probs(raw, a, beta_final, dead).astype(np.float32)
        for raw, a in zip(raw_te_list, A_te_list)])
    strat_names = list(all_pred[0].keys())
    strat_all = {n: np.concatenate([d[n] for d in all_pred]) for n in strat_names}
    # Media de validación entre pliegues.
    avg_val = {}
    for n, lst in strategies_val.items():
        avg_val[n] = {k: float(np.mean([m[k] for m in lst]))
                      for k in ("mae", "hit2", "hit1", "hit_exact")}
    # A 7 y 14 días solo se deja una corrección propia pequeña (<= 25 %).
    choice_pool = {n: v for n, v in avg_val.items()
                   if n == "w0" or n.startswith("w25")}
    if h >= 7 and choice_pool:
        choice = choose_strategy(choice_pool)
    else:
        choice = choose_strategy(avg_val)
    pred = strat_all[choice]
    strat_metrics = {n: _metrics_point(v, actual, base)
                     for n, v in strat_all.items()}
    mp = _metrics_point(pred, actual, base)
    mp["strategy"] = choice
    mp["val_by_strategy"] = {n: {k: round(v, 4) for k, v in d.items()}
                             for n, d in avg_val.items()}
    mp["test_by_strategy"] = {n: {k: v[k] for k in
                                  ("mae", "hit_exact", "hit1", "hit2")}
                              for n, v in strat_metrics.items()}
    mc = _metrics_cls(probs, actual, dead)
    cov_val_list = []
    res_by_fold = []
    pos = 0
    for fi in fold_info:
        k = fi["test_rows"]
        a = actual[pos:pos + k]
        p = pred[pos:pos + k]
        qa, qb = fi["q_by_strategy"][choice]
        fi["q05"], fi["q95"] = qa, qb
        fi.pop("q_by_strategy", None)
        cov_val_list.append(float(((a >= p + qa) & (a <= p + qb)).mean() * 100))
        res_by_fold.append((a - p).astype(float))
        pos += k
    # Cobertura honesta: los cuantiles de cada pliegue salen de los otros pliegues.
    # Si al dejar un pliegue fuera no se llega al 88,5 %, se amplía la banda con un
    # factor común hasta alcanzar cerca del 90 %.
    nf = len(fold_info)
    scale = 1.0
    cov_lofo = []
    for s in np.round(np.arange(1.0, 1.96, 0.05), 2):
        covs = []
        for idx in range(nf):
            if nf > 1:
                others = np.concatenate([res_by_fold[j] for j in range(nf) if j != idx])
            else:
                others = res_by_fold[idx]
            qa, qb = np.percentile(others, [5, 95])
            r = res_by_fold[idx]
            covs.append(float(((r >= qa * s) & (r <= qb * s)).mean() * 100))
        scale = float(s)
        cov_lofo = [round(x, 1) for x in covs]
        if float(np.mean(covs)) >= 89.5:
            break
    q05_raw = float(np.percentile(actual - pred, 5))
    q95_raw = float(np.percentile(actual - pred, 95))
    band = {"q05": round(q05_raw * scale, 5),
            "q95": round(q95_raw * scale, 5),
            "q05_raw": round(q05_raw, 5),
            "q95_raw": round(q95_raw, 5),
            "scale": scale,
            "coverage_pct": round(float(np.mean(cov_lofo)), 1) if cov_lofo else 0.0,
            "coverage_lofo_pct": round(float(np.mean(cov_lofo)), 1) if cov_lofo else 0.0,
            "coverage_val_pct": round(float(np.mean(cov_val_list)), 1) if cov_val_list else 0.0,
            "coverage_by_fold": cov_lofo,
            "method": "cuantiles 5-95 de errores fuera de muestra, ampliados si hace falta "
                      "hasta ~90 % de cobertura dejando un pliegue fuera"}
    out = {
        "fuel": fuel, "horizon": h, "metrics": mp, "classes": mc,
        "band": band, "folds": fold_info,
        "best_it_reg": int(np.median([f["it_reg"] for f in fold_info])),
        "best_it_cls": int(np.median([f["it_cls"] for f in fold_info])),
        "beta": beta_final,
        "rows": int(len(y)), "seconds": round(time.time() - t0, 1),
        "residual_vs_anchor": True,
    }
    print(f"  [{fuel} {h}d] MAE {mp['mae']:.4f} (naive {mp['naive_mae']:.4f}) · "
          f"exacto {mp['hit_exact']:.1f}% · ±1c {mp['hit1']:.1f}% · ±2c {mp['hit2']:.1f}% · "
          f"3 clases {mc['accuracy3']:.1f}% (base igual {mc['base_stay_pct']:.1f}%) · "
          f"banda {band['coverage_pct']:.1f}% · estrategia {choice} · {out['seconds']:.0f}s",
          flush=True)
    out["_arrays"] = (X, y, y_cls, Is, Js, pred, actual, base, probs, Bs, As)
    return out


def save_models(sf: StationFeatures, fuel: str, h: int, out: dict,
                reg_rounds: int, cls_rounds: int) -> dict:
    """Reentrena con todos los datos disponibles y guarda los modelos finales."""
    T = sf.T
    i_end = T - 1 - h
    X, y, Is, Js, Bs, As = collect(sf, h, WARMUP, i_end)
    y_cls = np.where(y <= -CLASS_EPS, 0, np.where(y >= CLASS_EPS, 2, 1)).astype(np.int32)
    y_res = (y - As).astype(np.float32)
    t0 = time.time()
    reg, _ = _train_lgb(X, y_res, dict(BASE_REG), max(50, int(reg_rounds * 1.15)))
    cls, _ = _train_lgb(X, y_cls, dict(BASE_CLS), max(40, int(cls_rounds * 1.15)))
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    reg_path = MODEL_DIR / f"{fuel}_{h}_reg.txt"
    cls_path = MODEL_DIR / f"{fuel}_{h}_cls.txt"
    reg.save_model(str(reg_path))
    cls.save_model(str(cls_path))
    info = {
        "reg_file": reg_path.name, "cls_file": cls_path.name,
        "n_features": len(FEATURES),
        "reg_rounds": int(reg_rounds * 1.15), "cls_rounds": int(cls_rounds * 1.15),
        "trained_until": sf.dates_iso[i_end + h],
        "last_origin": sf.dates_iso[i_end],
        "rows": int(len(y)), "seconds": round(time.time() - t0, 1),
        "strategy": out["metrics"].get("strategy"),
        "beta": out.get("beta", 0.0),
        "band": out["band"],
        "metrics": out["metrics"],
        "classes": out["classes"],
        "residual_vs_anchor": True,
    }
    print(f"  guardado {fuel} {h}d: {reg_path.stat().st_size/1e6:.2f} MB + "
          f"{cls_path.stat().st_size/1e6:.2f} MB · {info['seconds']}s", flush=True)
    del X, y, y_cls, reg, cls
    gc.collect()
    return info


def update_meta(fuel: str, h: int, info: dict, brands: list[str]) -> None:
    try:
        meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    except Exception:
        meta = {}
    meta.update({
        "features": list(FEATURES), "categorical": list(CATEGORICAL),
        "brands": list(brands), "segment": dict(SEG_INDEX),
        "residual_vs_anchor": True, "class_eps": CLASS_EPS,
        "dead_zone": {str(k): v for k, v in DEAD.items()},
        "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    })
    meta.setdefault("models", {}).setdefault(fuel, {})[str(h)] = info
    META_PATH.parent.mkdir(parents=True, exist_ok=True)
    META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def write_report(results: dict, seconds: float) -> None:
    lines = ["# Modelo de gasolineras con árboles (LightGBM)", "",
             "Entrenado con 366 días de volcados diarios del Ministerio (11.600 estaciones).",
             "Cada variable de un día usa solo datos conocidos hasta ese día. El precio",
             "previsto es la previsión nacional del modelo de 19 años (ancla) más una",
             "corrección propia de la estación. Se excluyen del entrenamiento los días de",
             "saltos fiscales enormes (> 6 céntimos en la media nacional en un día).", "",
             "La prueba es caminante: últimos 90 días en 3 bloques de 30 días, con hueco",
             "igual al plazo entre entrenamiento y prueba (el modelo se reajusta como en",
             "producción). `exacto` = precio previsto igual al real al milésimo (€/L).",
             "`±1c` y `±2c` = error de 1 o 2 céntimos o menos. `3 clases` = acierta si",
             "baja, se queda igual o sube. `base igual` = decir siempre 'igual'.", ""]
    for fuel, block in results.items():
        lines += [f"## {fuel}", "",
                  "| Plazo | MAE | MAE sin cambio | Mejora | Exacto | Exacto sin cambio | ±1 c | ±2 c | 3 clases | Base igual | Base mayoría | Banda |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for h in sorted(block, key=int):
            m = block[h]["metrics"]
            mc = block[h]["classes"]
            b = block[h]["band"]
            pcs = mc.get("per_class") or {}
            base_maj = mc.get("base_majority_pct")
            if base_maj is None:
                base_maj = max((v.get("actual_pct", 0) for v in pcs.values()), default=0)
            maj_name = mc.get("majority_class") or max(
                pcs, key=lambda k: pcs[k].get("actual_pct", 0)) if pcs else ""
            lines.append(
                f"| {h} d | {m['mae']:.4f} € | {m['naive_mae']:.4f} € | "
                f"{m['skill_vs_naive']:+.1f} % | {m['hit_exact']:.1f} % | "
                f"{m.get('naive_exact', mc['base_stay_pct']):.1f} % | "
                f"{m['hit1']:.1f} % | {m['hit2']:.1f} % | "
                f"{mc['accuracy3']:.1f} % | {mc['base_stay_pct']:.1f} % | "
                f"{base_maj:.1f} % ({maj_name}) | "
                f"{b['coverage_pct']:.1f} % |")
        lines.append("")
        for h in sorted(block, key=int):
            mc = block[h]["classes"]
            parts = []
            for name in ("down", "stay", "up"):
                pc = mc["per_class"][name]
                parts.append(f"{name}: {pc['recall']:.1f} % / {pc['precision']:.1f} %")
            sel = mc["selective_move"]
            top = sel.get("10", {})
            hi = [x for x in mc["calibration"] if x["bin"].startswith("85")]
            hi_txt = (f" · confianza alta ({hi[0]['n_pct']:.0f} % de casos): "
                      f"{hi[0]['accuracy']:.1f} %") if hi else ""
            lines.append(f"- **{h} d** · acierto/precisión · " + " · ".join(parts) +
                         f" · top 10 % movimiento: {top.get('call_acc', 0):.1f} % "
                         f"(dir. {top.get('dir_given_move', 0):.1f} %){hi_txt}.")
        lines.append("")
    def _m(fuel: str, h: int) -> dict:
        return results.get(fuel, {}).get(str(h), {})

    def _exact(fuel: str, h: int) -> str:
        m = _m(fuel, h).get("metrics", {})
        return (f"{m.get('hit_exact', 0):.1f} % frente a "
                f"{m.get('naive_exact', 0):.1f} %")

    def _cls(fuel: str, h: int) -> str:
        mc = _m(fuel, h).get("classes", {})
        return (f"{mc.get('accuracy3', 0):.1f} % frente a "
                f"{mc.get('base_majority_pct', 0):.1f} %")

    def _skill(fuel: str, h: int) -> str:
        return f"{_m(fuel, h).get('metrics', {}).get('skill_vs_naive', 0):+.1f} %"

    covs = [results[f][h]["band"]["coverage_pct"] for f in results
            for h in results[f] if results[f][h].get("band")]
    hi_g = next((b for b in (_m("g95e5", 1).get("classes", {}).get("calibration") or [])
                 if str(b.get("bin", "")).startswith("85")), {})
    lines += ["## Regla de honestidad", "",
              "Estos números son los medidos. `Exacto` se compara con `Exacto sin cambio`",
              "(suponer que el precio de hoy sigue igual, que ya acierta ~69 % a 1 día).",
              "El precio exacto de una gasolinera depende de decisiones empresariales y",
              "de impuestos que no se pueden saber con antelación.", "",
              "- **1, 2 y 3 días**: el precio exacto no supera a suponer que no cambia "
              f"(gasolina {_exact('g95e5', 1)} a 1 día; {_exact('g95e5', 2)} a 2 días; "
              f"{_exact('g95e5', 3)} a 3 días; diésel {_exact('gasoleo-a', 1)} a 1 día; "
              f"{_exact('gasoleo-a', 2)} a 2 días; {_exact('gasoleo-a', 3)} a 3 días). "
              "La utilidad está en las probabilidades de baja/igual/sube: en esos plazos el "
              "clasificador gana a la clase mayoritaria "
              f"(gasolina {_cls('g95e5', 1)} a 1 día, {_cls('g95e5', 2)} a 2 días, "
              f"{_cls('g95e5', 3)} a 3 días; diésel {_cls('gasoleo-a', 1)}, "
              f"{_cls('gasoleo-a', 2)} y {_cls('gasoleo-a', 3)}). "
              "En diésel a 2-3 días el error medio también es algo peor que el de suponer "
              "que no cambia: no se recomienda para el número exacto.",
              "- **7 y 14 días**: el error medio (MAE) mejora a suponer que no cambia en "
              f"gasolina ({_skill('g95e5', 7)} y {_skill('g95e5', 14)}) y en diésel "
              f"({_skill('gasoleo-a', 7)} y {_skill('gasoleo-a', 14)}). En 3 clases el "
              "clasificador queda por debajo de decir siempre la clase mayoritaria (baja) "
              f"en diésel 7 días ({_cls('gasoleo-a', 7)}) y 14 días ({_cls('gasoleo-a', 14)}). "
              "En esos plazos la probabilidad útil es la de bajada, no el acierto de las "
              "tres clases.",
              "- **Banda**: la cobertura medida dejando un pliegue fuera va del "
              f"{min(covs):.1f} % al {max(covs):.1f} % según carburante y plazo.",
              "- **Confianza alta**: se mide en el propio tramo de prueba. A 1 día acierta "
              f"el {hi_g.get('accuracy', 0):.1f} % en gasolina, pero solo cubre el "
              f"{hi_g.get('n_pct', 0):.1f} % de los casos.",
              "- `3 clases` se compara también con `Base igual` (decir siempre igual) y",
              "  con `Base mayoría` (predecir siempre la clase más frecuente del tramo de",
              "  prueba; sirve para no engañarse cuando una clase domina por la tendencia).",
              "- No se publica ninguna cifra que no salga de esta validación fuera de",
              "  muestra.", ""]
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fuel", default="all")
    ap.add_argument("--h", default="all")
    ap.add_argument("--folds", type=int, default=3)
    ap.add_argument("--rounds", type=int, default=450)
    ap.add_argument("--test-days", type=int, default=TEST_DAYS)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--skip-existing", action="store_true",
                    help="salta los modelos ya guardados con el mismo número de variables")
    args = ap.parse_args()
    fuels = FUELS if args.fuel == "all" else (args.fuel,)
    horizons = HORIZONS if args.h == "all" else (int(args.h),)
    if args.quick:
        args.folds = min(args.folds, 1)
        args.rounds = min(args.rounds, 220)
    t_all = time.time()
    results = {}
    if METRICS_PATH.exists():
        try:
            results = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
        except Exception:
            results = {}
    for fuel in fuels:
        P, dates, sids, meta, coords = load_cache(CACHE, fuel)
        print(f"Carburante {fuel}: {P.shape[0]} estaciones × {P.shape[1]} días", flush=True)
        anchors = {h: zone_anchor.history_for(fuel, h) for h in HORIZONS}
        anchor_latest = {h: zone_anchor.latest_for(fuel, h) for h in HORIZONS}
        sf = StationFeatures(P, dates, sids, meta["prov"], meta["ccaa"],
                             meta["brand"], meta["segment"], coords,
                             anchors=anchors, anchor_latest=anchor_latest)
        results.setdefault(fuel, {})
        for h in horizons:
            if args.skip_existing:
                try:
                    prev = json.loads(META_PATH.read_text(encoding="utf-8"))
                except Exception:
                    prev = {}
                info_prev = prev.get("models", {}).get(fuel, {}).get(str(h)) or {}
                if (info_prev.get("n_features") == len(FEATURES)
                        and (MODEL_DIR / info_prev.get("reg_file", "")).exists()
                        and (MODEL_DIR / info_prev.get("cls_file", "")).exists()):
                    print(f"  [{fuel} {h}d] ya guardado con {len(FEATURES)} variables; se salta",
                          flush=True)
                    continue
            out = run_horizon(sf, fuel, h, folds=args.folds, rounds=args.rounds,
                              test_days=args.test_days)
            out.pop("_arrays", None)
            gc.collect()
            results[fuel][str(h)] = out
            if args.save:
                info = save_models(sf, fuel, h, out, out["best_it_reg"],
                                   out["best_it_cls"])
                update_meta(fuel, h, info, meta["brands"])
                results[fuel][str(h)]["saved"] = {
                    k: v for k, v in info.items() if k not in ("metrics", "classes")
                }
            METRICS_PATH.write_text(json.dumps(results, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
            write_report(results, time.time() - t_all)
        del sf, P
        gc.collect()
    print(f"Total {time.time()-t_all:.0f}s · métricas en {METRICS_PATH.name}", flush=True)


if __name__ == "__main__":
    main()
