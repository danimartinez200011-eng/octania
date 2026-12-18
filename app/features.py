"""Variables del modelo, agrupadas por familias para poder experimentar."""
from __future__ import annotations

import math
from datetime import date
from functools import lru_cache

import numpy as np

BARREL_LITERS = 158.987
STEP_EPS = 5e-4  # un cambio menor que esto no cuenta como cambio de precio

# ---------------------------------------------------------------- festivos
def _easter(year: int) -> date:
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


@lru_cache(maxsize=1)
def holidays() -> list[date]:
    out: set[date] = set()
    for y in range(2006, 2031):
        out.update(
            date(y, m, d)
            for m, d in ((1, 1), (1, 6), (5, 1), (8, 15), (10, 12),
                         (11, 1), (12, 6), (12, 8), (12, 25))
        )
        out.add(_easter(y) - __import__("datetime").timedelta(days=2))  # Viernes Santo
    return sorted(out)


def days_to_holiday(d: date, limit: int = 21) -> int:
    for h in holidays():
        if h >= d:
            delta = (h - d).days
            return delta if delta <= limit else limit
    return limit


# -------------------------------------------------------------- variables
GROUPS = {
    "precio": [
        "p_now", "ret_1", "ret_3", "ret_7", "ret_14", "ret_28",
        "d_7", "d_14", "d_28", "ema_dev_7", "ema_dev_28", "aceleracion",
    ],
    "crudo": [
        "brent", "brent_d7", "brent_d14", "brent_ret7", "brent_dev28",
        "eurusd", "eurusd_ret7", "coste", "coste_ret7", "margen", "margen_z",
    ],
    "calendario": [
        "dow_sin", "dow_cos", "semana_sin", "semana_cos",
        "dia_mes", "festivo_cerca",
    ],
    "extra": [
        "vol_7", "vol_28", "rango_14", "ratio_anual", "pct_positivos_14",
    ],
    "escalon": [
        "dias_sin_cambio", "ultimo_cambio", "dow_cambio_sin", "dow_cambio_cos",
    ],
}

SETS = {
    "S1": GROUPS["precio"],
    "S2": GROUPS["precio"] + GROUPS["crudo"],
    "S3": GROUPS["precio"] + GROUPS["crudo"] + GROUPS["calendario"],
    "S4": GROUPS["precio"] + GROUPS["crudo"] + GROUPS["calendario"] + GROUPS["extra"],
    "S5": GROUPS["precio"] + GROUPS["crudo"] + GROUPS["calendario"]
          + GROUPS["extra"] + GROUPS["escalon"],
}

ALL_FEATURES = SETS["S5"]

# Texto para la interfaz.
PRETTY = {
    "p_now": "precio actual",
    "ret_1": "cambio de ayer",
    "ret_3": "impulso 3 días",
    "ret_7": "impulso 7 días",
    "ret_14": "impulso 14 días",
    "ret_28": "impulso 28 días",
    "d_7": "diferencia 7 días",
    "d_14": "diferencia 14 días",
    "d_28": "diferencia 28 días",
    "ema_dev_7": "desvío sobre media 7",
    "ema_dev_28": "desvío sobre media 28",
    "aceleracion": "aceleración del precio",
    "brent": "Brent",
    "brent_d7": "Brent, 7 días",
    "brent_d14": "Brent, 14 días",
    "brent_ret7": "Brent, impulso 7",
    "brent_dev28": "Brent sobre su media",
    "eurusd": "euro-dólar",
    "eurusd_ret7": "euro-dólar, impulso",
    "coste": "coste del crudo",
    "coste_ret7": "coste, impulso 7",
    "margen": "margen frente al crudo",
    "margen_z": "margen atípico",
    "dow_sin": "día de la semana",
    "dow_cos": "día de la semana",
    "semana_sin": "época del año",
    "semana_cos": "época del año",
    "dia_mes": "día del mes",
    "festivo_cerca": "festivo cerca",
    "vol_7": "volatilidad 7",
    "vol_28": "volatilidad 28",
    "rango_14": "rango de 14 días",
    "ratio_anual": "precio frente a hace un año",
    "pct_positivos_14": "días al alza de 14",
    "dias_sin_cambio": "días sin cambiar",
    "ultimo_cambio": "tamaño del último cambio",
    "dow_cambio_sin": "día del último cambio",
    "dow_cambio_cos": "día del último cambio",
}

MIN_HISTORY = 380  # hace falta un año para la variable anual


def _ema(x: np.ndarray, span: int) -> np.ndarray:
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(x)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = alpha * x[i] + (1 - alpha) * out[i - 1]
    return out


def _returns(x: np.ndarray) -> np.ndarray:
    r = np.zeros_like(x)
    r[1:] = np.diff(x) / np.maximum(x[:-1], 1e-6)
    return r


def context(p: np.ndarray, b: np.ndarray, e: np.ndarray) -> dict:
    """Series auxiliares calculadas una vez (no dependen del día)."""
    rets = _returns(p)
    cost = b / BARREL_LITERS * e
    margen = p - cost
    m_mu = np.array([margen[max(0, i - 27):i + 1].mean() for i in range(len(p))])
    m_sd = np.array([margen[max(0, i - 27):i + 1].std() for i in range(len(p))])
    # Los precios se mueven a saltos: guardamos cuándo fue el último y de cuánto.
    last = np.zeros(len(p), dtype=int)
    last_change = np.zeros(len(p))
    for i in range(1, len(p)):
        if abs(float(p[i] - p[i - 1])) >= STEP_EPS:
            last[i] = i
            last_change[i] = float(p[i] - p[i - 1])
        else:
            last[i] = last[i - 1]
            last_change[i] = last_change[i - 1]
    return {
        "ret": rets,
        "ema7": _ema(p, 7),
        "ema28": _ema(p, 28),
        "cost": cost,
        "margen": margen,
        "margen_mu": m_mu,
        "margen_sd": np.maximum(m_sd, 1e-4),
        "last": last,
        "last_change": last_change,
    }


def values(p, b, e, dates, i: int, ctx: dict) -> dict:
    d = dates[i]
    cost = float(ctx["cost"][i])
    cost7 = float(ctx["cost"][i - 7])
    margen = float(ctx["margen"][i])
    w = d.isocalendar()[1]
    dow = d.weekday()
    ret = ctx["ret"]
    vol7 = float(ret[i - 6:i + 1].std())
    vol28 = float(ret[i - 27:i + 1].std())
    win14 = p[i - 13:i + 1]
    return {
        "p_now": float(p[i]),
        "ret_1": float(ret[i] * 100),
        "ret_3": float((p[i] / p[i - 3] - 1) * 100),
        "ret_7": float((p[i] / p[i - 7] - 1) * 100),
        "ret_14": float((p[i] / p[i - 14] - 1) * 100),
        "ret_28": float((p[i] / p[i - 28] - 1) * 100),
        "d_7": float(p[i] - p[i - 7]),
        "d_14": float(p[i] - p[i - 14]),
        "d_28": float(p[i] - p[i - 28]),
        "ema_dev_7": float(p[i] - ctx["ema7"][i]),
        "ema_dev_28": float(p[i] - ctx["ema28"][i]),
        "aceleracion": float((p[i] / p[i - 7] - p[i - 7] / p[i - 14]) * 100),
        "brent": float(b[i]),
        "brent_d7": float(b[i] - b[i - 7]),
        "brent_d14": float(b[i] - b[i - 14]),
        "brent_ret7": float((b[i] / b[i - 7] - 1) * 100),
        "brent_dev28": float(b[i] - b[i - 27:i + 1].mean()),
        "eurusd": float(e[i]),
        "eurusd_ret7": float((e[i] / e[i - 7] - 1) * 100),
        "coste": cost,
        "coste_ret7": float((cost / cost7 - 1) * 100),
        "margen": margen,
        "margen_z": float((margen - ctx["margen_mu"][i]) / ctx["margen_sd"][i]),
        "dow_sin": math.sin(2 * math.pi * dow / 7),
        "dow_cos": math.cos(2 * math.pi * dow / 7),
        "semana_sin": math.sin(2 * math.pi * w / 52.0),
        "semana_cos": math.cos(2 * math.pi * w / 52.0),
        "dia_mes": float(d.day) / 31.0,
        "festivo_cerca": 1.0 if days_to_holiday(d, 14) <= 3 else 0.0,
        "vol_7": vol7 * 100,
        "vol_28": vol28 * 100,
        "rango_14": float(win14.max() - win14.min()),
        "ratio_anual": float((p[i] / p[i - 364] - 1) * 100),
        "pct_positivos_14": float((np.diff(win14) > 0).mean()),
        "dias_sin_cambio": float(i - ctx["last"][i]),
        "ultimo_cambio": float(ctx["last_change"][i]),
        "dow_cambio_sin": math.sin(2 * math.pi * dates[ctx["last"][i]].weekday() / 7),
        "dow_cambio_cos": math.cos(2 * math.pi * dates[ctx["last"][i]].weekday() / 7),
    }


def build(p, b, e, dates, horizon: int, names: list[str]):
    """Matriz de variables, objetivo y posiciones. El objetivo mira al futuro."""
    ctx = context(p, b, e)
    X, y, idx, base = [], [], [], []
    n = len(p)
    for i in range(MIN_HISTORY, n - horizon):
        row = values(p, b, e, dates, i, ctx)
        X.append([row[k] for k in names])
        y.append(float(p[i + horizon]))
        base.append(float(p[i]))
        idx.append(i)
    return (
        np.asarray(X, dtype=float),
        np.asarray(y, dtype=float),
        np.asarray(idx),
        np.asarray(base, dtype=float),
    )


def row_now(p, b, e, dates, names: list[str]) -> np.ndarray:
    ctx = context(p, b, e)
    r = values(p, b, e, dates, len(p) - 1, ctx)
    return np.asarray([r[k] for k in names], dtype=float)


def top_drivers(names, contrib, k=5):
    order = np.argsort(-np.abs(contrib))[:k]
    return [
        {"name": PRETTY.get(names[i], names[i]), "value": round(float(contrib[i]), 4)}
        for i in order
    ]
