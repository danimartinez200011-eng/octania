"""Compara objetivos de regresión y reglas de decisión con el mismo corte.

Uso: python -m scripts.gbm_experiments --fuel g95e5 --h 1 --test-days 60
"""
from __future__ import annotations

import argparse
import gc
import time
import warnings

import numpy as np

from app.station_features import StationFeatures, load_cache
from scripts import gbm_lab as lab

ROOT_CACHE = lab.CACHE


def run(fuel: str, h: int, test_days: int, rounds: int, quick: bool = True):
    P, dates, sids, meta, coords = load_cache(ROOT_CACHE, fuel)
    sf = StationFeatures(P, dates, sids, meta["prov"], meta["ccaa"],
                         meta["brand"], meta["segment"], coords)
    T = sf.T
    i_end = T - 1 - h
    test_start = max(lab.WARMUP + 45, T - test_days)
    X, y, Is, Js, Bs = lab.collect(sf, h, lab.WARMUP, i_end)
    y_cls = np.where(y <= -lab.CLASS_EPS, 0,
                     np.where(y >= lab.CLASS_EPS, 2, 1)).astype(np.int32)
    max_train_i = test_start - h - 1
    train_days = max_train_i - lab.WARMUP + 1
    val_days = max(8, int(train_days * 0.15))
    val_start = max_train_i - val_days + 1
    tr = np.flatnonzero(Is < (val_start - h))
    va = np.flatnonzero((Is >= val_start) & (Is <= max_train_i))
    te = np.flatnonzero(Is >= test_start)
    print(f"{fuel} {h}d · filas {len(y):,} · train {len(tr):,} val {len(va):,} test {len(te):,}", flush=True)
    Xtr, ytr = X[tr], y[tr]
    Xva, yva = X[va], y[va]
    yta = y[te]
    bte = Bs[te]

    variants = {
        "l1": dict(objective="regression_l1", metric="l1"),
        "l2": dict(objective="regression", metric="l2"),
        "huber": dict(objective="huber", metric="l2", alpha=0.01),
        "fair": dict(objective="fair", metric="l2", fair_c=0.01),
    }
    preds = {}
    for name, extra in variants.items():
        t0 = time.time()
        params = dict(lab.BASE_REG)
        params.update(extra)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            model, it = lab._train_lgb(Xtr, ytr, params, rounds, Xva, yva, es=35)
        preds[name] = model.predict(X[te], num_iteration=it)
        m = lab._metrics_point(preds[name], yta, bte)
        vp = model.predict(Xva, num_iteration=it)
        mv = lab._metrics_point(vp, yva, Bs[va])
        print(f"  reg {name:5s}: it {it:3d} · test MAE {m['mae']:.4f} hit1 {m['hit1']:.1f} "
              f"hit2 {m['hit2']:.1f} exact {m['hit_exact']:.1f} bias {m['bias']:+.4f} · "
              f"val MAE {mv['mae']:.4f} · {time.time()-t0:.0f}s", flush=True)
        del model
        gc.collect()

    # Clasificador y regla de decisión.
    t0 = time.time()
    cls, itc = lab._train_lgb(Xtr, y_cls[tr], dict(lab.BASE_CLS), rounds,
                              Xva, y_cls[va], es=30)
    pva = lab._predict_probs(cls, Xva, itc)
    pte = lab._predict_probs(cls, X[te], itc)
    dead = {1: 0.001, 2: 0.001, 3: 0.002, 7: 0.003, 14: 0.004}.get(h, 0.002)
    base = lab._metrics_cls(pte, yta, dead)
    print(f"  cls: it {itc} · acc3 {base['accuracy3']:.1f}% · base {base['base_stay_pct']:.1f}% · {time.time()-t0:.0f}s", flush=True)
    # Regla: multiplicador a la probabilidad de moverse.
    best = None
    for alpha in (0.7, 0.8, 0.9, 0.95, 1.0, 1.05, 1.1, 1.2, 1.3, 1.5):
        def decide(p):
            stay = p[:, 1]
            mov = np.maximum(p[:, 0], p[:, 2]) * alpha
            pred = np.where(stay >= mov, 1, np.where(p[:, 2] >= p[:, 0], 2, 0))
            return pred
        tr_cls = np.where(yva <= -lab.CLASS_EPS, 0,
                          np.where(yva >= lab.CLASS_EPS, 2, 1)).astype(np.int32)
        accv = float((decide(pva) == tr_cls).mean() * 100)
        te_cls = np.where(yta <= -lab.CLASS_EPS, 0,
                          np.where(yta >= lab.CLASS_EPS, 2, 1)).astype(np.int32)
        acct = float((decide(pte) == te_cls).mean() * 100)
        if best is None or accv > best[0]:
            best = (accv, alpha, acct)
        print(f"    alpha {alpha:.2f}: val acc {accv:.2f}% · test acc {acct:.2f}%", flush=True)
    print(f"  mejor por validación: alpha {best[1]:.2f} · val {best[0]:.2f}% · test {best[2]:.2f}%", flush=True)
    # Estrategias de precio usando el mejor regresor y probabilidades.
    ytr_abs = ytr
    pos, neg = ytr_abs[ytr_abs >= lab.CLASS_EPS], ytr_abs[ytr_abs <= -lab.CLASS_EPS]
    mu_up, mu_dn = float(pos.mean()), float(neg.mean())
    med_up, med_dn = float(np.median(pos)), float(np.median(neg))
    for name, pred in preds.items():
        strat = lab.make_strategies(pte, pred, mu_up, mu_dn, med_up, med_dn) if hasattr(lab, "make_strategies") else None
        if strat is None:
            pc = np.argmax(pte, axis=1)
            strat = {
                "reg": pred,
                "mode_reg": np.where(pc == 1, 0.0, np.where(pc == 2, np.maximum(pred, 0), np.minimum(pred, 0))),
                "exp_mean": pte[:, 2] * mu_up + pte[:, 0] * mu_dn,
                "mode_med": np.where(pc == 1, 0.0, np.where(pc == 2, med_up, med_dn)),
            }
        for sn, sp in strat.items():
            m = lab._metrics_point(sp, yta, bte)
            print(f"    {name}/{sn:9s}: MAE {m['mae']:.4f} ±1c {m['hit1']:.1f} ±2c {m['hit2']:.1f} exacto {m['hit_exact']:.1f}", flush=True)
    del X, y, Is, Js, Bs, sf, P
    gc.collect()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fuel", default="g95e5")
    ap.add_argument("--h", type=int, default=1)
    ap.add_argument("--test-days", type=int, default=60)
    ap.add_argument("--rounds", type=int, default=220)
    args = ap.parse_args()
    run(args.fuel, args.h, args.test_days, args.rounds)


if __name__ == "__main__":
    main()
