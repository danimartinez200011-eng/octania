"""Variables del modelo de gasolineras con árboles (LightGBM).

Todas las señales de un día se calculan solo con precios y datos conocidos
hasta ese día (a las 23:59). Incluye el comportamiento propio de la estación,
su entorno competitivo, su zona, el calendario y el crudo en euros.
"""
from __future__ import annotations

import csv
import warnings
from bisect import bisect_right
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from .config import DATA
from .features import days_to_holiday, holidays
from .station_model import (NEIGHBOR_K, NEIGHBOR_RADIUS_KM, _haversine_km,
                            build_neighbors)

STEP = 5e-4
BARREL_LITERS = 158.987
SEG_INDEX = {"abanderada": 0, "low_cost": 1, "hipermercado": 2,
             "cooperativa": 3, "independiente": 4}
SEG_LOW = 1

FEATURES = [
    "p_now", "gap_prov", "gap_ccaa", "gap_nat", "gap_neigh", "gap_low",
    "gap_min", "rank_neigh", "n_neigh", "frac_low", "gap_brand",
    "chg_1", "chg_2", "chg_3", "chg_5", "chg_7", "chg_14", "chg_28",
    "rel_chg_7", "rel_chg_14", "rel_chg_28", "accel",
    "sin_cambio", "last_change", "freq_7", "freq_14", "freq_30", "freq_60",
    "p_change_dow", "streak_dir", "vol_7", "vol_28", "coverage_60", "age_days",
    "dow", "dia_mes", "festivo", "semana_sin", "semana_cos",
    "ccaa_chg_1", "ccaa_chg_3", "ccaa_chg_7", "ccaa_chg_14", "ccaa_chg_28",
    "ccaa_accel", "ccaa_moved_1", "ccaa_moved_3", "prov_moved_1", "nat_moved_1",
    "prov_chg_1", "prov_chg_3", "prov_chg_7", "prov_chg_14",
    "nat_chg_1", "nat_chg_7", "nat_chg_14", "zone_fcst_h",
    "neigh_chg_1", "neigh_chg_3", "neigh_chg_7", "neigh_moved_1", "low_chg_1",
    "rel_neigh_7", "hfreq_60", "hmag_60", "hdir_60",
    "ccaa_vol_14", "margin", "margin_z", "cost_chg_1", "cost_chg_7",
    "cost_chg_14", "brent_ret_1", "brent_ret_3", "brent_ret_7", "brent_ret_14",
    "brent_ret_21", "cost_chg_3", "cost_chg_21", "eurusd_ret_7",
    # Ampliación (v2): 78 variables nuevas hasta 162.
    "chg_4", "chg_10", "chg_21", "chg_60", "rel_chg_1", "rel_chg_3",
    "freq_3", "freq_10", "up_share_14", "up_share_30",
    "avg_up_30", "avg_down_30", "vol_14", "vol_60",
    "range_7", "range_28", "pos_60", "since_up", "since_down",
    "last_up_size", "last_down_size", "max_abs_30",
    "ccaa_chg_2", "ccaa_chg_5", "ccaa_chg_21",
    "prov_chg_2", "prov_chg_5", "prov_chg_10", "prov_chg_21",
    "nat_chg_2", "nat_chg_3", "nat_chg_5", "nat_chg_10", "nat_chg_21",
    "ccaa_moved_7", "prov_moved_7", "nat_moved_3", "nat_moved_7",
    "ccaa_up_1", "ccaa_down_1",
    "neigh_chg_2", "neigh_chg_14", "low_chg_7",
    "gap_brand_nat", "gap_brand_ccaa", "brand_chg_7",
    "rank_prov", "rank_ccaa", "rank_nat",
    "finde", "finde_prox", "fin_mes", "inicio_mes", "verano", "navidad",
    "hfreq_14", "hmag_14", "hdir_14", "hfreq_30", "hmag_30", "hdir_30",
    "zone_fcst_1", "zone_fcst_slope",
    "brent_ret_2", "brent_ret_5", "brent_ret_10", "brent_ret_28",
    "eurusd_ret_1", "eurusd_ret_3", "eurusd_ret_14",
    "cost_chg_2", "cost_chg_5", "cost_chg_10",
    "brent_vol_7", "brent_vol_28",
    "margin_chg_1", "margin_chg_7", "margin_chg_14",
    "prov", "ccaa", "brand", "segment",
]
CATEGORICAL = ["dow", "prov", "ccaa", "brand", "segment"]
PRETTY = {
    "p_now": "precio actual", "gap_prov": "hueco con su provincia",
    "gap_ccaa": "hueco con su comunidad", "gap_nat": "hueco con España",
    "gap_neigh": "hueco con sus vecinas", "gap_low": "hueco con low-cost",
    "gap_min": "hueco con la más barata cercana", "rank_neigh": "posición entre vecinas",
    "n_neigh": "gasolineras cerca", "frac_low": "low-cost cerca",
    "gap_brand": "hueco de su marca", "chg_1": "cambio de ayer",
    "chg_2": "cambio en 2 días", "chg_3": "cambio en 3 días",
    "chg_5": "cambio en 5 días", "chg_7": "cambio en 7 días",
    "chg_14": "cambio en 14 días", "chg_28": "cambio en 28 días",
    "rel_chg_7": "cambio frente a su comunidad (7 d)",
    "rel_chg_14": "cambio frente a su comunidad (14 d)",
    "rel_chg_28": "cambio frente a su comunidad (28 d)",
    "accel": "aceleración", "sin_cambio": "días sin cambiar",
    "last_change": "tamaño del último cambio", "freq_7": "frecuencia de cambio 7 d",
    "freq_14": "frecuencia de cambio 14 d", "freq_30": "frecuencia de cambio 30 d",
    "freq_60": "frecuencia de cambio 60 d", "p_change_dow": "suele cambiar este día",
    "streak_dir": "rachas en la misma dirección", "vol_7": "volatilidad 7 d",
    "vol_28": "volatilidad 28 d", "coverage_60": "días con dato",
    "age_days": "antigüedad en la serie", "dow": "día de la semana",
    "dia_mes": "día del mes", "festivo": "festivo cerca",
    "semana_sin": "época del año", "semana_cos": "época del año",
    "ccaa_chg_1": "cambio de su comunidad ayer", "ccaa_chg_3": "cambio de su comunidad 3 d",
    "ccaa_chg_7": "impulso de su comunidad 7 d", "ccaa_chg_14": "impulso de su comunidad 14 d",
    "ccaa_chg_28": "impulso de su comunidad 28 d", "ccaa_accel": "aceleración de su comunidad",
    "ccaa_moved_1": "estaciones de su comunidad que cambiaron ayer",
    "ccaa_moved_3": "estaciones de su comunidad que cambiaron (3 d)",
    "prov_moved_1": "estaciones de su provincia que cambiaron ayer",
    "nat_moved_1": "estaciones de España que cambiaron ayer",
    "prov_chg_1": "cambio de su provincia ayer",
    "prov_chg_3": "cambio de su provincia 3 d", "prov_chg_7": "impulso provincia 7 d",
    "prov_chg_14": "impulso provincia 14 d", "nat_chg_1": "cambio de España ayer",
    "nat_chg_7": "impulso de España 7 d", "nat_chg_14": "impulso de España 14 d",
    "zone_fcst_h": "previsión nacional a este plazo",
    "neigh_chg_1": "cambio de vecinas ayer", "neigh_chg_3": "cambio de vecinas 3 d",
    "neigh_chg_7": "cambio de vecinas 7 d", "neigh_moved_1": "vecinas que cambiaron ayer",
    "low_chg_1": "cambio de low-cost ayer", "rel_neigh_7": "cambio frente a sus vecinas (7 d)",
    "hfreq_60": "frecuencia de cambio a este plazo",
    "hmag_60": "tamaño típico del cambio a este plazo",
    "hdir_60": "sesgo reciente a este plazo",
    "ccaa_vol_14": "volatilidad de su comunidad",
    "margin": "margen frente al crudo", "margin_z": "margen atípico",
    "cost_chg_1": "coste del crudo ayer", "cost_chg_7": "coste del crudo 7 d",
    "cost_chg_14": "coste del crudo 14 d", "brent_ret_1": "Brent ayer",
    "brent_ret_3": "Brent 3 d", "brent_ret_7": "Brent 7 d", "brent_ret_14": "Brent 14 d",
    "brent_ret_21": "Brent 21 d", "cost_chg_3": "coste del crudo 3 d",
    "cost_chg_21": "coste del crudo 21 d",
    "eurusd_ret_7": "euro-dólar 7 d", "prov": "provincia", "ccaa": "comunidad",
    "brand": "marca", "segment": "tipo de estación",
    "chg_4": "cambio en 4 días", "chg_10": "cambio en 10 días",
    "chg_21": "cambio en 21 días", "chg_60": "cambio en 60 días",
    "rel_chg_1": "cambio frente a su comunidad (1 d)",
    "rel_chg_3": "cambio frente a su comunidad (3 d)",
    "freq_3": "frecuencia de cambio 3 d", "freq_10": "frecuencia de cambio 10 d",
    "up_share_14": "proporción de subidas 14 d",
    "up_share_30": "proporción de subidas 30 d",
    "avg_up_30": "subida media 30 d", "avg_down_30": "bajada media 30 d",
    "vol_14": "volatilidad 14 d", "vol_60": "volatilidad 60 d",
    "range_7": "recorrido 7 d", "range_28": "recorrido 28 d",
    "pos_60": "posición en su recorrido de 60 d",
    "since_up": "días desde la última subida",
    "since_down": "días desde la última bajada",
    "last_up_size": "tamaño de la última subida",
    "last_down_size": "tamaño de la última bajada",
    "max_abs_30": "mayor cambio en 30 d",
    "ccaa_chg_2": "cambio de su comunidad 2 d",
    "ccaa_chg_5": "cambio de su comunidad 5 d",
    "ccaa_chg_21": "impulso de su comunidad 21 d",
    "prov_chg_2": "cambio de su provincia 2 d",
    "prov_chg_5": "cambio de su provincia 5 d",
    "prov_chg_10": "cambio de su provincia 10 d",
    "prov_chg_21": "impulso de su provincia 21 d",
    "nat_chg_2": "cambio de España 2 d", "nat_chg_3": "cambio de España 3 d",
    "nat_chg_5": "cambio de España 5 d", "nat_chg_10": "cambio de España 10 d",
    "nat_chg_21": "impulso de España 21 d",
    "ccaa_moved_7": "estaciones de su comunidad que cambiaron (7 d)",
    "prov_moved_7": "estaciones de su provincia que cambiaron (7 d)",
    "nat_moved_3": "estaciones de España que cambiaron (3 d)",
    "nat_moved_7": "estaciones de España que cambiaron (7 d)",
    "ccaa_up_1": "subidas en su comunidad ayer",
    "ccaa_down_1": "bajadas en su comunidad ayer",
    "neigh_chg_2": "cambio de vecinas 2 d", "neigh_chg_14": "cambio de vecinas 14 d",
    "low_chg_7": "cambio de low-cost 7 d",
    "gap_brand_nat": "hueco con su marca en España",
    "gap_brand_ccaa": "hueco con su marca en su comunidad",
    "brand_chg_7": "cambio de su marca 7 d",
    "rank_prov": "posición de precio en su provincia",
    "rank_ccaa": "posición de precio en su comunidad",
    "rank_nat": "posición de precio en España",
    "finde": "fin de semana", "finde_prox": "mañana es fin de semana o festivo",
    "fin_mes": "final de mes", "inicio_mes": "inicio de mes",
    "verano": "verano", "navidad": "Navidad",
    "hfreq_14": "frecuencia de cambio a este plazo (14 d)",
    "hmag_14": "tamaño típico a este plazo (14 d)",
    "hdir_14": "sesgo reciente a este plazo (14 d)",
    "hfreq_30": "frecuencia de cambio a este plazo (30 d)",
    "hmag_30": "tamaño típico a este plazo (30 d)",
    "hdir_30": "sesgo reciente a este plazo (30 d)",
    "zone_fcst_1": "previsión nacional a 1 día",
    "zone_fcst_slope": "pendiente de la previsión nacional",
    "brent_ret_2": "Brent 2 d", "brent_ret_5": "Brent 5 d",
    "brent_ret_10": "Brent 10 d", "brent_ret_28": "Brent 28 d",
    "eurusd_ret_1": "euro-dólar ayer", "eurusd_ret_3": "euro-dólar 3 d",
    "eurusd_ret_14": "euro-dólar 14 d",
    "cost_chg_2": "coste del crudo 2 d", "cost_chg_5": "coste del crudo 5 d",
    "cost_chg_10": "coste del crudo 10 d",
    "brent_vol_7": "volatilidad del Brent 7 d",
    "brent_vol_28": "volatilidad del Brent 28 d",
    "margin_chg_1": "cambio del margen ayer",
    "margin_chg_7": "cambio del margen 7 d",
    "margin_chg_14": "cambio del margen 14 d",
}


def load_fred_csv(series: str) -> list[tuple[str, float]]:
    """Lee data/<serie>.csv de FRED (fecha, valor), sin huecos."""
    path = DATA / f"{series}.csv"
    out: list[tuple[str, float]] = []
    try:
        with path.open(encoding="utf-8", newline="") as fh:
            for row in csv.reader(fh):
                if len(row) < 2 or not row[0][:4].isdigit():
                    continue
                try:
                    v = float(row[1])
                except ValueError:
                    continue
                if np.isfinite(v):
                    out.append((row[0], v))
    except Exception:
        pass
    out.sort()
    return out


def align_macro(dates_iso: list[str], brent_rows, eur_rows) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Alinea Brent y EUR/USD a cada día del histórico (último dato conocido)."""
    def series(rows):
        rows = sorted(rows or [])
        xs = [r[0] for r in rows]
        vs = np.asarray([r[1] for r in rows], dtype=np.float64)
        out = np.full(len(dates_iso), np.nan)
        for n, iso in enumerate(dates_iso):
            k = bisect_right(xs, iso) - 1
            if k >= 0:
                out[n] = vs[k]
        return out

    b = series(brent_rows)
    e = series(eur_rows)
    # Rellenar extremos con el primer valor válido si faltara alguno.
    for arr in (b, e):
        ok = np.isfinite(arr)
        if ok.any() and not ok.all():
            first = int(np.argmax(ok))
            arr[:first] = arr[first]
            last_i = first
            for n in range(first + 1, len(arr)):
                if np.isfinite(arr[n]):
                    last_i = n
                else:
                    arr[n] = arr[last_i]
    cost = b / BARREL_LITERS * e
    return b, e, cost


def _roll_sum(A: np.ndarray, k: int) -> np.ndarray:
    cs = np.cumsum(A, axis=1, dtype=np.float64)
    out = cs.copy()
    if A.shape[1] > k:
        out[:, k:] = cs[:, k:] - cs[:, :-k]
    return out


def _roll_max(A: np.ndarray, k: int) -> np.ndarray:
    """Máximo de los últimos k días (incluido el día actual)."""
    out = np.array(A, dtype=np.float32, copy=True)
    for s in range(1, k):
        out[:, s:] = np.fmax(out[:, s:], A[:, :-s])
    return out


def _roll_min(A: np.ndarray, k: int) -> np.ndarray:
    """Mínimo de los últimos k días (incluido el día actual)."""
    out = np.array(A, dtype=np.float32, copy=True)
    for s in range(1, k):
        out[:, s:] = np.fmin(out[:, s:], A[:, :-s])
    return out


class StationFeatures:
    """Calcula la matriz de variables (estaciones × variables) de un día i."""

    def __init__(self, P, dates, sids, prov, ccaa, brand, segment, coords,
                 brent_rows=None, eur_rows=None,
                 radius_km: float = NEIGHBOR_RADIUS_KM, k: int = NEIGHBOR_K,
                 anchors: dict[int, dict[str, float]] | None = None,
                 anchor_latest: dict[int, float] | None = None):
        self.P = np.asarray(P, dtype=np.float32)
        self.S, self.T = self.P.shape
        self.dates_iso = [d if isinstance(d, str) else d.isoformat() for d in dates]
        self.dates = [date.fromisoformat(d) for d in self.dates_iso]
        self.weekdays = np.asarray([d.weekday() for d in self.dates], dtype=np.int32)
        self.weeks = np.asarray([d.isocalendar()[1] for d in self.dates], dtype=np.float64)
        self.sids = list(sids)
        self.prov = np.asarray(prov, dtype=np.int32)
        self.ccaa = np.asarray(ccaa, dtype=np.int32)
        self.brand = np.asarray(brand, dtype=np.int32)
        self.segment = np.asarray(segment, dtype=np.int32)

        # Macro
        if brent_rows is None:
            brent_rows = load_fred_csv("DCOILBRENTEU")
        if eur_rows is None:
            eur_rows = load_fred_csv("DEXUSEU")
        self.brent, self.eurusd, self.cost = align_macro(self.dates_iso, brent_rows, eur_rows)

        def _vol_ret(arr: np.ndarray, w: int) -> np.ndarray:
            r = np.zeros(len(arr), dtype=np.float64)
            if len(arr) > 1:
                ok = np.isfinite(arr[1:]) & np.isfinite(arr[:-1]) & (arr[:-1] != 0)
                r[1:] = np.where(ok, arr[1:] / np.where(ok, arr[:-1], 1.0) - 1.0, 0.0)
            out = np.zeros(len(arr), dtype=np.float32)
            for t in range(len(arr)):
                sl = r[max(0, t - w + 1):t + 1]
                out[t] = float(np.std(sl) * 100.0) if len(sl) > 1 else 0.0
            return out

        self.brent_vol7 = _vol_ret(self.brent, 7)
        self.brent_vol28 = _vol_ret(self.brent, 28)

        P = self.P
        S, T = self.S, self.T
        finite = np.isfinite(P)
        # Precio con arrastre: si un día no hay dato, vale el último conocido.
        P_ff = P.copy()
        last = np.full(S, np.nan, dtype=np.float32)
        for t in range(T):
            v = P[:, t]
            last = np.where(np.isfinite(v), v, last)
            P_ff[:, t] = last
        self.P_ff = P_ff
        D = np.zeros_like(P_ff)
        D[:, 1:] = P_ff[:, 1:] - P_ff[:, :-1]
        self.D = D
        moved = np.zeros((S, T), dtype=bool)
        moved[:, 1:] = np.isfinite(D[:, 1:]) & (np.abs(D[:, 1:]) >= STEP)
        self.moved = moved

        # Días sin cambiar y último cambio.
        since = np.zeros((S, T), dtype=np.float32)
        lastc = np.zeros((S, T), dtype=np.float32)
        for t in range(1, T):
            m = moved[:, t]
            since[:, t] = np.where(m, 0.0, np.minimum(since[:, t - 1] + 1.0, 60.0))
            lastc[:, t] = np.where(m, D[:, t], lastc[:, t - 1])
        self.since = since
        self.lastc = lastc

        # Racha en la misma dirección.
        streak = np.zeros((S, T), dtype=np.int8)
        for t in range(1, T):
            up = moved[:, t] & (D[:, t] > 0)
            dn = moved[:, t] & (D[:, t] < 0)
            prev = streak[:, t - 1].astype(np.int16)
            nxt = np.where(up, np.where(prev > 0, prev + 1, 1),
                           np.where(dn, np.where(prev < 0, prev - 1, -1), 0))
            streak[:, t] = np.clip(nxt, -20, 20)
        self.streak = streak

        # Días desde la última subida/bajada y tamaño de la última subida/bajada.
        since_up = np.full((S, T), 60.0, dtype=np.float32)
        since_dn = np.full((S, T), 60.0, dtype=np.float32)
        last_up = np.zeros((S, T), dtype=np.float32)
        last_dn = np.zeros((S, T), dtype=np.float32)
        for t in range(1, T):
            up = moved[:, t] & (D[:, t] > 0)
            dn = moved[:, t] & (D[:, t] < 0)
            since_up[:, t] = np.where(up, 0.0, np.minimum(since_up[:, t - 1] + 1.0, 60.0))
            since_dn[:, t] = np.where(dn, 0.0, np.minimum(since_dn[:, t - 1] + 1.0, 60.0))
            last_up[:, t] = np.where(up, D[:, t], last_up[:, t - 1])
            last_dn[:, t] = np.where(dn, D[:, t], last_dn[:, t - 1])
        self.since_up = since_up
        self.since_dn = since_dn
        self.last_up = last_up
        self.last_dn = last_dn

        # Frecuencias y volatilidad (solo con datos hasta t).
        started = np.isfinite(P_ff).astype(np.float32)
        absd = np.where(np.isfinite(D), np.abs(D), 0.0).astype(np.float32)
        moved_f = moved.astype(np.float32)
        self.freq = {}
        self.vol = {}
        for w in (3, 7, 10, 14, 28, 30, 60):
            denom = np.maximum(_roll_sum(started, w), 1.0)
            self.freq[w] = (_roll_sum(moved_f, w) / denom).astype(np.float32)
            self.vol[w] = (_roll_sum(absd, w) / denom).astype(np.float32)
        self.coverage_60 = (self.freq[60] * 0 + _roll_sum(started, 60) / 60.0).astype(np.float32)
        # Edad: días con dato desde el primero.
        self.age = np.cumsum(started, axis=1).astype(np.float32)

        # Proporción de subidas y tamaño medio de subidas/bajadas (14 y 30 días).
        up_f = (moved & (D > 0)).astype(np.float32)
        dn_f = (moved & (D < 0)).astype(np.float32)
        up_sz = np.where(up_f > 0, D, 0.0).astype(np.float32)
        dn_sz = np.where(dn_f > 0, -D, 0.0).astype(np.float32)
        self.up_share = {}
        self.avg_up = {}
        self.avg_dn = {}
        for w in (14, 30):
            mv = _roll_sum(moved_f, w)
            self.up_share[w] = (_roll_sum(up_f, w) / np.maximum(mv, 1e-6)).astype(np.float32)
            self.avg_up[w] = (_roll_sum(up_sz, w) / np.maximum(_roll_sum(up_f, w), 1.0)).astype(np.float32)
            self.avg_dn[w] = (_roll_sum(dn_sz, w) / np.maximum(_roll_sum(dn_f, w), 1.0)).astype(np.float32)

        # Recorrido, posición en el recorrido de 60 días y mayor cambio en 30 días.
        self.range7 = (_roll_max(P_ff, 7) - _roll_min(P_ff, 7)).astype(np.float32)
        self.range28 = (_roll_max(P_ff, 28) - _roll_min(P_ff, 28)).astype(np.float32)
        mx60 = _roll_max(P_ff, 60)
        mn60 = _roll_min(P_ff, 60)
        self.pos60 = ((P_ff - mn60) / np.maximum(mx60 - mn60, 1e-4)).astype(np.float32)
        del mx60, mn60
        self.max_abs30 = _roll_max(absd, 30).astype(np.float32)

        # Probabilidad de cambiar según el día de la semana.
        p_dow = np.zeros((S, T), dtype=np.float32)
        by_dow = np.zeros((S, 7), dtype=np.float64)
        cnt_dow = np.zeros((S, 7), dtype=np.float64)
        for t in range(T):
            wd = int(self.weekdays[t])
            cnt_dow[:, wd] += started[:, t]
            by_dow[:, wd] += moved_f[:, t]
            p_dow[:, t] = by_dow[:, wd] / np.maximum(cnt_dow[:, wd], 1.0)
        self.p_dow = p_dow

        # Medias de provincia, comunidad y nación.
        self.prov_unq, self.prov_idx = np.unique(self.prov, return_inverse=True)
        self.ccaa_unq, self.ccaa_idx = np.unique(self.ccaa, return_inverse=True)
        PMg = np.full((len(self.prov_unq), T), np.nan, dtype=np.float64)
        CMg = np.full((len(self.ccaa_unq), T), np.nan, dtype=np.float64)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for g in range(len(self.prov_unq)):
                PMg[g] = np.nanmean(P[self.prov_idx == g], axis=0)
            for g in range(len(self.ccaa_unq)):
                CMg[g] = np.nanmean(P[self.ccaa_idx == g], axis=0)
            self.nat = np.nanmean(P, axis=0)
        self.PMg = PMg
        self.CMg = CMg

        # Amplitud: proporción de estaciones que cambian el precio cada día.
        started_f = started.astype(np.float64)
        moved_f64 = moved.astype(np.float64)
        self.breadth_ccaa = np.zeros((len(self.ccaa_unq), T), dtype=np.float32)
        self.breadth_ccaa_up = np.zeros((len(self.ccaa_unq), T), dtype=np.float32)
        self.breadth_ccaa_dn = np.zeros((len(self.ccaa_unq), T), dtype=np.float32)
        self.breadth_prov = np.zeros((len(self.prov_unq), T), dtype=np.float32)
        self.breadth_nat = np.zeros(T, dtype=np.float32)
        up_f64 = (moved & (D > 0)).astype(np.float64)
        dn_f64 = (moved & (D < 0)).astype(np.float64)
        for g in range(len(self.ccaa_unq)):
            m = self.ccaa_idx == g
            cnt = started_f[m].sum(axis=0)
            sm = moved_f64[m].sum(axis=0)
            self.breadth_ccaa[g] = np.where(cnt > 0, sm / np.maximum(cnt, 1), 0.0)
            self.breadth_ccaa_up[g] = np.where(cnt > 0, up_f64[m].sum(axis=0) / np.maximum(cnt, 1), 0.0)
            self.breadth_ccaa_dn[g] = np.where(cnt > 0, dn_f64[m].sum(axis=0) / np.maximum(cnt, 1), 0.0)
        for g in range(len(self.prov_unq)):
            m = self.prov_idx == g
            cnt = started_f[m].sum(axis=0)
            sm = moved_f64[m].sum(axis=0)
            self.breadth_prov[g] = np.where(cnt > 0, sm / np.maximum(cnt, 1), 0.0)
        cnt = started_f.sum(axis=0)
        sm = moved_f64.sum(axis=0)
        self.breadth_nat = np.where(cnt > 0, sm / np.maximum(cnt, 1), 0.0)
        c3 = _roll_sum(self.breadth_ccaa, 3)
        self.breadth_ccaa3 = (c3 / 3.0).astype(np.float32)
        self.breadth_ccaa7 = (_roll_sum(self.breadth_ccaa, 7) / 7.0).astype(np.float32)
        self.breadth_prov7 = (_roll_sum(self.breadth_prov, 7) / 7.0).astype(np.float32)
        self.breadth_nat3 = (_roll_sum(self.breadth_nat[None, :], 3)[0] / 3.0).astype(np.float32)
        self.breadth_nat7 = (_roll_sum(self.breadth_nat[None, :], 7)[0] / 7.0).astype(np.float32)

        # Posición del precio dentro de su provincia, comunidad y nación.
        self.rank_prov = np.full((S, T), 0.5, dtype=np.float32)
        self.rank_ccaa = np.full((S, T), 0.5, dtype=np.float32)
        self.rank_nat = np.full((S, T), 0.5, dtype=np.float32)
        for t in range(T):
            p_t = P_ff[:, t]
            ok_t = np.isfinite(p_t)
            if not ok_t.any():
                continue
            v = p_t[ok_t]
            order = np.argsort(v, kind="mergesort")
            r = np.empty(len(v), dtype=np.float32)
            r[order] = np.arange(len(v), dtype=np.float32) / max(len(v) - 1, 1)
            self.rank_nat[ok_t, t] = r
            for arr, idx, unq in ((self.rank_prov, self.prov_idx, self.prov_unq),
                                  (self.rank_ccaa, self.ccaa_idx, self.ccaa_unq)):
                for g in range(len(unq)):
                    m = (idx == g) & ok_t
                    if m.sum() < 2:
                        continue
                    vg = p_t[m]
                    og = np.argsort(vg, kind="mergesort")
                    rg = np.empty(len(vg), dtype=np.float32)
                    rg[og] = np.arange(len(vg), dtype=np.float32) / max(len(vg) - 1, 1)
                    arr[m, t] = rg

        # Volatilidad de la comunidad y margen frente al crudo.
        cvol = np.zeros_like(CMg)
        margen = CMg - self.cost[None, :]
        mmean = np.zeros_like(margen)
        msd = np.zeros_like(margen)
        for g in range(len(self.ccaa_unq)):
            ad = np.zeros(T)
            dv = np.diff(CMg[g]) if T > 1 else np.array([])
            if T > 1:
                ad[1:] = np.where(np.isfinite(dv), np.abs(dv), 0.0)
            cs = np.cumsum(ad)
            vol = cs.copy()
            if T > 14:
                vol[14:] = cs[14:] - cs[:-14]
            cvol[g] = vol / 14.0
            for t in range(T):
                sl = margen[g, max(0, t - 27):t + 1]
                sl = sl[np.isfinite(sl)]
                if len(sl):
                    mmean[g, t] = sl.mean()
                    msd[g, t] = sl.std()
        msd = np.maximum(msd, 1e-4)
        self.cvol = cvol
        self.margin = margen
        self.margin_z = (margen - mmean) / msd

        # Vecinos (radio y número iguales que en el modelo actual).
        coord_map = {}
        for j, sid in enumerate(self.sids):
            c = coords.get(sid) if isinstance(coords, dict) else None
            if c is not None and c[0] is not None and c[1] is not None:
                coord_map[sid] = (float(c[0]), float(c[1]))
        nb_lists = build_neighbors(coord_map, radius_km=radius_km, k=k)
        sindex = {sid: j for j, sid in enumerate(self.sids)}
        K = max(1, int(k))
        nb_idx = np.full((S, K), -1, dtype=np.int32)
        for j, sid in enumerate(self.sids):
            lst = [sindex[x] for x in nb_lists.get(sid, ()) if x in sindex][:K]
            for a, x in enumerate(lst):
                nb_idx[j, a] = x
        self.nb_idx = nb_idx
        nb_valid = nb_idx >= 0
        nb_clip = np.where(nb_valid, nb_idx, 0)
        low_flag = nb_valid & (self.segment[nb_clip] == SEG_LOW)
        self.NBM = np.full((S, T), np.nan, dtype=np.float32)
        self.NBMIN = np.full((S, T), np.nan, dtype=np.float32)
        self.NBLM = np.full((S, T), np.nan, dtype=np.float32)
        self.NN = np.zeros((S, T), dtype=np.float32)
        self.NBCHG = np.zeros((S, T), dtype=np.float32)
        self.NBLCH = np.zeros((S, T), dtype=np.float32)
        self.NBMOV = np.zeros((S, T), dtype=np.float32)
        self.FL = np.zeros((S, T), dtype=np.float32)
        for t in range(T):
            vals = np.where(nb_valid, P[nb_clip, t], np.nan).astype(np.float64)
            ok = np.isfinite(vals)
            cnt = ok.sum(axis=1)
            self.NN[:, t] = np.minimum(cnt, 10) / 10.0
            mean = np.where(cnt > 0, np.nansum(vals, axis=1) / np.maximum(cnt, 1), np.nan)
            self.NBM[:, t] = mean
            big = np.where(ok, vals, np.inf)
            mn = big.min(axis=1)
            self.NBMIN[:, t] = np.where(np.isfinite(mn), mn, np.nan)
            low_ok = ok & low_flag
            lc = low_ok.sum(axis=1)
            self.FL[:, t] = np.where(cnt > 0, lc / np.maximum(cnt, 1), 0.0)
            lv = np.where(low_flag, vals, np.nan)
            self.NBLM[:, t] = np.where(lc > 0, np.nansum(lv, axis=1) / np.maximum(lc, 1), np.nan)
            if t > 0:
                prev = np.where(nb_valid, P[nb_clip, t - 1], np.nan).astype(np.float64)
                dv = vals - prev
                d_ok = np.isfinite(dv)
                dc = d_ok.sum(axis=1)
                self.NBCHG[:, t] = np.where(dc > 0, np.nansum(dv, axis=1) / np.maximum(dc, 1), 0.0)
                self.NBMOV[:, t] = np.where(cnt > 0, (d_ok & (np.abs(dv) >= STEP)).sum(axis=1) / np.maximum(cnt, 1), 0.0)
                ldv = np.where(low_flag, dv, np.nan)
                ldk = np.isfinite(ldv)
                ldc = ldk.sum(axis=1)
                self.NBLCH[:, t] = np.where(ldc > 0, np.nansum(ldv, axis=1) / np.maximum(ldc, 1), 0.0)

        # Calendario
        hol = set(holidays())
        self.festivo = np.zeros(T, dtype=np.float32)
        self.dia_mes = np.zeros(T, dtype=np.float32)
        self.finde = np.zeros(T, dtype=np.float32)
        self.finde_prox = np.zeros(T, dtype=np.float32)
        self.fin_mes = np.zeros(T, dtype=np.float32)
        self.inicio_mes = np.zeros(T, dtype=np.float32)
        self.verano = np.zeros(T, dtype=np.float32)
        self.navidad = np.zeros(T, dtype=np.float32)
        for t, d in enumerate(self.dates):
            self.festivo[t] = 1.0 if days_to_holiday(d, 14) <= 3 else 0.0
            self.dia_mes[t] = d.day / 31.0
            self.finde[t] = 1.0 if d.weekday() >= 5 else 0.0
            nxt = d + timedelta(days=1)
            self.finde_prox[t] = 1.0 if (nxt.weekday() >= 5 or nxt in hol) else 0.0
            self.fin_mes[t] = 1.0 if d.day >= 28 else 0.0
            self.inicio_mes[t] = 1.0 if d.day <= 3 else 0.0
            self.verano[t] = 1.0 if d.month in (7, 8) else 0.0
            self.navidad[t] = 1.0 if ((d.month == 12 and d.day >= 20) or (d.month == 1 and d.day <= 6)) else 0.0
        self._week_sin = np.sin(2 * np.pi * self.weeks / 52.0).astype(np.float32)
        self._week_cos = np.cos(2 * np.pi * self.weeks / 52.0).astype(np.float32)
        self._h_cache: dict[tuple[int, int], tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        self._anchors = anchors or {}
        self._anchor_latest = anchor_latest or {}
        self._anchor_arrays: dict[int, np.ndarray] = {}
        self.F = len(FEATURES)

    def anchor_at(self, h: int, i: int) -> float:
        """Previsión nacional (cambio €/L) para el día de origen i y plazo h."""
        if i == self.T - 1 and h in self._anchor_latest:
            v = self._anchor_latest[h]
            if v is not None and np.isfinite(v):
                return float(v)
        arr = self._anchor_arrays.get(h)
        if arr is None:
            mp = self._anchors.get(h) or {}
            arr = np.array([mp.get(iso, 0.0) for iso in self.dates_iso], dtype=np.float32)
            arr = np.nan_to_num(arr, nan=0.0)
            self._anchor_arrays[h] = arr
        return float(arr[i]) if 0 <= i < self.T else 0.0

    def _h_feats(self, h: int, w: int = 60) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Frecuencia, tamaño y sesgo de los cambios a h días en los últimos w días."""
        key = (h, w)
        hit = self._h_cache.get(key)
        if hit is not None:
            return hit
        P_ff = self.P_ff
        T = self.T
        dh = np.zeros_like(P_ff)
        if h < T:
            dh[:, h:] = P_ff[:, h:] - P_ff[:, :-h]
        ok = np.isfinite(dh) & np.isfinite(P_ff)
        valid = ok.astype(np.float32)
        denom = np.maximum(_roll_sum(valid, w), 1.0)
        moved = (ok & (np.abs(dh) >= STEP)).astype(np.float32)
        absd = np.where(ok, np.abs(dh), 0.0).astype(np.float32)
        sgn = np.where(ok, np.sign(dh), 0.0).astype(np.float32)
        hfreq = (_roll_sum(moved, w) / denom).astype(np.float32)
        hmag = (_roll_sum(absd, w) / denom).astype(np.float32)
        hdir = (_roll_sum(sgn, w) / denom).astype(np.float32)
        self._h_cache[key] = (hfreq, hmag, hdir)
        return self._h_cache[key]

    # ------------------------------------------------------------------ helpers
    def _lag_ff(self, k: int, i: int) -> np.ndarray:
        j = max(0, i - k)
        arr = self.P_ff[:, j]
        return np.where(np.isfinite(arr), arr, self.P_ff[:, i])

    def _zone_chg(self, G: np.ndarray, idx: np.ndarray, i: int, k: int) -> np.ndarray:
        if i - k < 0:
            return np.zeros(G.shape[0], dtype=np.float64)[idx]
        a, b = G[:, i], G[:, i - k]
        v = np.where(np.isfinite(a) & np.isfinite(b), a - b, 0.0)
        return v[idx]

    def matrix_at(self, i: int, h: int | None = None) -> np.ndarray:
        """Variables (S × F) del día i, calculadas solo con datos hasta i."""
        P, P_ff = self.P, self.P_ff
        p = P_ff[:, i].astype(np.float64)
        p = np.where(np.isfinite(p), p, np.nan)
        price = self.P[:, i].astype(np.float64)
        p = np.where(np.isfinite(price), price, p)

        prov_mean = self.PMg[self.prov_idx, i]
        ccaa_mean = self.CMg[self.ccaa_idx, i]
        nat = self.nat[i]
        gap_prov = p - prov_mean
        gap_ccaa = p - ccaa_mean
        gap_nat = p - nat

        nbm = self.NBM[:, i].astype(np.float64)
        nbm_chg1 = self.NBCHG[:, i].astype(np.float64)
        nbm_prev = self.NBM[:, max(0, i - 1)].astype(np.float64)
        gap_neigh = np.where(np.isfinite(nbm), p - nbm, 0.0)
        gap_low = np.where(np.isfinite(self.NBLM[:, i]), p - self.NBLM[:, i], 0.0)
        gap_min = np.where(np.isfinite(self.NBMIN[:, i]), p - self.NBMIN[:, i], 0.0)
        frac_low = self.FL[:, i].astype(np.float64)

        # Posición relativa entre sus vecinas.
        nb_valid = self.nb_idx >= 0
        nb_clip = np.where(nb_valid, self.nb_idx, 0)
        nvals = np.where(nb_valid, P[nb_clip, i], np.nan).astype(np.float64)
        ok_n = np.isfinite(nvals)
        cheaper = (nvals < p[:, None]) & ok_n
        rank = np.where(ok_n.sum(axis=1) > 0,
                        cheaper.sum(axis=1) / np.maximum(ok_n.sum(axis=1), 1), 0.5)

        # Hueco con la media de su marca en su provincia (solo si hay 3+).
        resid = p - prov_mean
        key = self.brand * 100 + self.prov
        nkeys = int(key.max()) + 1 if len(key) else 1
        ok = np.isfinite(resid)
        sums = np.bincount(key[ok], weights=resid[ok], minlength=nkeys)
        cnts = np.bincount(key[ok], minlength=nkeys)
        bg = np.where(cnts[key] >= 3, sums[key] / np.maximum(cnts[key], 1), 0.0)
        gap_brand = p - (prov_mean + bg)

        # Hueco con la media de su marca en España y en su comunidad.
        okp = np.isfinite(p)
        bkey = self.brand
        nbk = int(bkey.max()) + 1 if len(bkey) else 1
        bsum = np.bincount(bkey[okp], weights=p[okp], minlength=nbk)
        bcnt = np.bincount(bkey[okp], minlength=nbk)
        bmean = bsum / np.maximum(bcnt, 1)
        gap_brand_nat = np.where(okp & (bcnt[bkey] >= 3), p - bmean[bkey], 0.0)
        key2 = self.brand * 100 + self.ccaa
        nkeys2 = int(key2.max()) + 1 if len(key2) else 1
        sums2 = np.bincount(key2[okp], weights=p[okp], minlength=nkeys2)
        cnts2 = np.bincount(key2[okp], minlength=nkeys2)
        gap_brand_ccaa = np.where(okp & (cnts2[key2] >= 3),
                                  p - sums2[key2] / np.maximum(cnts2[key2], 1), 0.0)
        chg7_all = p - self._lag_ff(7, i)
        bsum7 = np.bincount(bkey[okp], weights=np.nan_to_num(chg7_all[okp], nan=0.0),
                            minlength=nbk)
        brand_chg7 = np.where(bcnt[bkey] >= 3,
                              bsum7[bkey] / np.maximum(bcnt[bkey], 1), 0.0)

        # Cambios propios.
        chg = {k: p - self._lag_ff(k, i) for k in (1, 2, 3, 4, 5, 7, 10, 14, 21, 28, 60)}
        ccaa_chg = {k: self._zone_chg(self.CMg, self.ccaa_idx, i, k)
                    for k in (1, 2, 3, 5, 7, 14, 21, 28)}
        prov_chg = {k: self._zone_chg(self.PMg, self.prov_idx, i, k)
                    for k in (1, 2, 3, 5, 7, 10, 14, 21)}
        nat_chg = {}
        for k in (1, 2, 3, 5, 7, 10, 14, 21):
            if i - k >= 0 and np.isfinite(self.nat[i]) and np.isfinite(self.nat[i - k]):
                nat_chg[k] = float(self.nat[i] - self.nat[i - k])
            else:
                nat_chg[k] = 0.0

        nbm_lag2 = self.NBM[:, max(0, i - 2)].astype(np.float64)
        neigh_chg2 = np.where(np.isfinite(nbm) & np.isfinite(nbm_lag2), nbm - nbm_lag2, 0.0)
        nbm_lag = self.NBM[:, max(0, i - 3)].astype(np.float64)
        neigh_chg3 = np.where(np.isfinite(nbm) & np.isfinite(nbm_lag), nbm - nbm_lag, 0.0)
        nbm_lag7 = self.NBM[:, max(0, i - 7)].astype(np.float64)
        neigh_chg7 = np.where(np.isfinite(nbm) & np.isfinite(nbm_lag7), nbm - nbm_lag7, 0.0)
        nbm_lag14 = self.NBM[:, max(0, i - 14)].astype(np.float64)
        neigh_chg14 = np.where(np.isfinite(nbm) & np.isfinite(nbm_lag14), nbm - nbm_lag14, 0.0)
        nblm = self.NBLM[:, i].astype(np.float64)
        nblm_lag7 = self.NBLM[:, max(0, i - 7)].astype(np.float64)
        low_chg7 = np.where(np.isfinite(nblm) & np.isfinite(nblm_lag7), nblm - nblm_lag7, 0.0)
        if h is not None:
            hfreq_s, hmag_s, hdir_s = self._h_feats(h, 60)
            hfreq = hfreq_s[:, i].astype(np.float64)
            hmag = hmag_s[:, i].astype(np.float64)
            hdir = hdir_s[:, i].astype(np.float64)
            h14 = self._h_feats(h, 14)
            h30 = self._h_feats(h, 30)
            hfreq14 = h14[0][:, i].astype(np.float64)
            hmag14 = h14[1][:, i].astype(np.float64)
            hdir14 = h14[2][:, i].astype(np.float64)
            hfreq30 = h30[0][:, i].astype(np.float64)
            hmag30 = h30[1][:, i].astype(np.float64)
            hdir30 = h30[2][:, i].astype(np.float64)
        else:
            zero = np.zeros(self.S, dtype=np.float64)
            hfreq = hmag = hdir = zero
            hfreq14 = hmag14 = hdir14 = zero
            hfreq30 = hmag30 = hdir30 = zero
        anchor_val = self.anchor_at(h, i) if h is not None else 0.0
        anchor_1 = self.anchor_at(1, i) if h is not None else 0.0
        zone_slope = (anchor_val - anchor_1) / float(h) if h else 0.0

        cost = self.cost
        def cost_chg(k: int) -> float:
            if i - k < 0 or not np.isfinite(cost[i]) or not np.isfinite(cost[i - k]):
                return 0.0
            return float(cost[i] - cost[i - k])

        ccaa_accel = (self.CMg[:, i] - self.CMg[:, max(0, i - 7)])
        if i >= 14:
            ccaa_accel = ccaa_accel - (self.CMg[:, i - 7] - self.CMg[:, i - 14])
        else:
            ccaa_accel = ccaa_accel * 0.0
        ccaa_accel = np.nan_to_num(ccaa_accel, nan=0.0)[self.ccaa_idx]

        def mchg(k: int) -> np.ndarray:
            if i - k < 0:
                return np.zeros(self.S, dtype=np.float64)
            a = self.margin[self.ccaa_idx, i]
            b = self.margin[self.ccaa_idx, i - k]
            return np.where(np.isfinite(a) & np.isfinite(b), a - b, 0.0)

        def bret(k: int) -> float:
            if i - k < 0 or not np.isfinite(self.brent[i]) or not np.isfinite(self.brent[i - k]):
                return 0.0
            return float(self.brent[i] / self.brent[i - k] - 1.0) * 100.0

        def eret(k: int) -> float:
            if i - k < 0 or not np.isfinite(self.eurusd[i]) or not np.isfinite(self.eurusd[i - k]):
                return 0.0
            return float(self.eurusd[i] / self.eurusd[i - k] - 1.0) * 100.0

        dow = int(self.weekdays[i])
        cols = {
            "p_now": p,
            "gap_prov": gap_prov,
            "gap_ccaa": gap_ccaa,
            "gap_nat": gap_nat,
            "gap_neigh": gap_neigh,
            "gap_low": gap_low,
            "gap_min": gap_min,
            "rank_neigh": rank,
            "n_neigh": self.NN[:, i].astype(np.float64),
            "frac_low": frac_low,
            "gap_brand": gap_brand,
            "chg_1": chg[1], "chg_2": chg[2], "chg_3": chg[3], "chg_5": chg[5],
            "chg_7": chg[7], "chg_14": chg[14], "chg_28": chg[28],
            "rel_chg_7": chg[7] - ccaa_chg[7],
            "rel_chg_14": chg[14] - ccaa_chg[14],
            "rel_chg_28": chg[28] - ccaa_chg[28],
            "accel": chg[7] - chg[14] + chg[7],
            "sin_cambio": self.since[:, i].astype(np.float64),
            "last_change": self.lastc[:, i].astype(np.float64),
            "freq_7": self.freq[7][:, i], "freq_14": self.freq[14][:, i],
            "freq_30": self.freq[30][:, i], "freq_60": self.freq[60][:, i],
            "p_change_dow": self.p_dow[:, i].astype(np.float64),
            "streak_dir": self.streak[:, i].astype(np.float64),
            "vol_7": self.vol[7][:, i], "vol_28": self.vol[28][:, i],
            "coverage_60": self.coverage_60[:, i],
            "age_days": np.minimum(self.age[:, i], 365.0),
            "dow": np.full(self.S, dow, dtype=np.float64),
            "dia_mes": np.full(self.S, float(self.dia_mes[i])),
            "festivo": np.full(self.S, float(self.festivo[i])),
            "semana_sin": np.full(self.S, float(self._week_sin[i])),
            "semana_cos": np.full(self.S, float(self._week_cos[i])),
            "ccaa_chg_1": ccaa_chg[1], "ccaa_chg_3": ccaa_chg[3],
            "ccaa_chg_7": ccaa_chg[7], "ccaa_chg_14": ccaa_chg[14],
            "ccaa_chg_28": ccaa_chg[28],
            "ccaa_accel": ccaa_accel,
            "ccaa_moved_1": self.breadth_ccaa[self.ccaa_idx, i],
            "ccaa_moved_3": self.breadth_ccaa3[self.ccaa_idx, i],
            "prov_moved_1": self.breadth_prov[self.prov_idx, i],
            "nat_moved_1": np.full(self.S, float(self.breadth_nat[i])),
            "prov_chg_1": prov_chg[1], "prov_chg_3": prov_chg[3],
            "prov_chg_7": prov_chg[7], "prov_chg_14": prov_chg[14],
            "nat_chg_1": np.full(self.S, nat_chg[1]),
            "nat_chg_7": np.full(self.S, nat_chg[7]),
            "nat_chg_14": np.full(self.S, nat_chg[14]),
            "zone_fcst_h": np.full(self.S, anchor_val),
            "neigh_chg_1": nbm_chg1,
            "neigh_chg_3": neigh_chg3,
            "neigh_chg_7": neigh_chg7,
            "neigh_moved_1": self.NBMOV[:, i].astype(np.float64),
            "low_chg_1": self.NBLCH[:, i].astype(np.float64),
            "rel_neigh_7": chg[7] - neigh_chg7,
            "hfreq_60": hfreq, "hmag_60": hmag, "hdir_60": hdir,
            "ccaa_vol_14": self.cvol[self.ccaa_idx, i],
            "margin": np.full(self.S, float(self.margin[self.ccaa_idx[0], i]) if np.isfinite(self.margin[:, i]).any() else 0.0),
            "margin_z": self.margin_z[self.ccaa_idx, i],
            "cost_chg_1": np.full(self.S, cost_chg(1)),
            "cost_chg_7": np.full(self.S, cost_chg(7)),
            "cost_chg_14": np.full(self.S, cost_chg(14)),
            "cost_chg_3": np.full(self.S, cost_chg(3)),
            "cost_chg_21": np.full(self.S, cost_chg(21)),
            "brent_ret_1": np.full(self.S, bret(1)),
            "brent_ret_3": np.full(self.S, bret(3)),
            "brent_ret_7": np.full(self.S, bret(7)),
            "brent_ret_14": np.full(self.S, bret(14)),
            "brent_ret_21": np.full(self.S, bret(21)),
            "eurusd_ret_7": np.full(self.S, eret(7)),
            # v2: variables propias
            "chg_4": chg[4], "chg_10": chg[10], "chg_21": chg[21], "chg_60": chg[60],
            "rel_chg_1": chg[1] - ccaa_chg[1],
            "rel_chg_3": chg[3] - ccaa_chg[3],
            "freq_3": self.freq[3][:, i], "freq_10": self.freq[10][:, i],
            "up_share_14": self.up_share[14][:, i], "up_share_30": self.up_share[30][:, i],
            "avg_up_30": self.avg_up[30][:, i], "avg_down_30": self.avg_dn[30][:, i],
            "vol_14": self.vol[14][:, i], "vol_60": self.vol[60][:, i],
            "range_7": self.range7[:, i], "range_28": self.range28[:, i],
            "pos_60": self.pos60[:, i],
            "since_up": self.since_up[:, i], "since_down": self.since_dn[:, i],
            "last_up_size": self.last_up[:, i], "last_down_size": self.last_dn[:, i],
            "max_abs_30": self.max_abs30[:, i],
            # v2: zona
            "ccaa_chg_2": ccaa_chg[2], "ccaa_chg_5": ccaa_chg[5], "ccaa_chg_21": ccaa_chg[21],
            "prov_chg_2": prov_chg[2], "prov_chg_5": prov_chg[5],
            "prov_chg_10": prov_chg[10], "prov_chg_21": prov_chg[21],
            "nat_chg_2": np.full(self.S, nat_chg[2]),
            "nat_chg_3": np.full(self.S, nat_chg[3]),
            "nat_chg_5": np.full(self.S, nat_chg[5]),
            "nat_chg_10": np.full(self.S, nat_chg[10]),
            "nat_chg_21": np.full(self.S, nat_chg[21]),
            "ccaa_moved_7": self.breadth_ccaa7[self.ccaa_idx, i],
            "prov_moved_7": self.breadth_prov7[self.prov_idx, i],
            "nat_moved_3": np.full(self.S, float(self.breadth_nat3[i])),
            "nat_moved_7": np.full(self.S, float(self.breadth_nat7[i])),
            "ccaa_up_1": self.breadth_ccaa_up[self.ccaa_idx, i],
            "ccaa_down_1": self.breadth_ccaa_dn[self.ccaa_idx, i],
            # v2: vecinas, marca y posición
            "neigh_chg_2": neigh_chg2, "neigh_chg_14": neigh_chg14,
            "low_chg_7": low_chg7,
            "gap_brand_nat": gap_brand_nat, "gap_brand_ccaa": gap_brand_ccaa,
            "brand_chg_7": brand_chg7,
            "rank_prov": self.rank_prov[:, i].astype(np.float64),
            "rank_ccaa": self.rank_ccaa[:, i].astype(np.float64),
            "rank_nat": self.rank_nat[:, i].astype(np.float64),
            # v2: calendario
            "finde": np.full(self.S, float(self.finde[i])),
            "finde_prox": np.full(self.S, float(self.finde_prox[i])),
            "fin_mes": np.full(self.S, float(self.fin_mes[i])),
            "inicio_mes": np.full(self.S, float(self.inicio_mes[i])),
            "verano": np.full(self.S, float(self.verano[i])),
            "navidad": np.full(self.S, float(self.navidad[i])),
            # v2: plazo y previsión nacional
            "hfreq_14": hfreq14, "hmag_14": hmag14, "hdir_14": hdir14,
            "hfreq_30": hfreq30, "hmag_30": hmag30, "hdir_30": hdir30,
            "zone_fcst_1": np.full(self.S, float(anchor_1)),
            "zone_fcst_slope": np.full(self.S, float(zone_slope)),
            # v2: crudo, euro y margen
            "brent_ret_2": np.full(self.S, bret(2)),
            "brent_ret_5": np.full(self.S, bret(5)),
            "brent_ret_10": np.full(self.S, bret(10)),
            "brent_ret_28": np.full(self.S, bret(28)),
            "eurusd_ret_1": np.full(self.S, eret(1)),
            "eurusd_ret_3": np.full(self.S, eret(3)),
            "eurusd_ret_14": np.full(self.S, eret(14)),
            "cost_chg_2": np.full(self.S, cost_chg(2)),
            "cost_chg_5": np.full(self.S, cost_chg(5)),
            "cost_chg_10": np.full(self.S, cost_chg(10)),
            "brent_vol_7": np.full(self.S, float(self.brent_vol7[i])),
            "brent_vol_28": np.full(self.S, float(self.brent_vol28[i])),
            "margin_chg_1": mchg(1), "margin_chg_7": mchg(7), "margin_chg_14": mchg(14),
            "prov": self.prov.astype(np.float64),
            "ccaa": self.ccaa.astype(np.float64),
            "brand": self.brand.astype(np.float64),
            "segment": self.segment.astype(np.float64),
        }
        # El margen es de la comunidad de cada estación (no el de la primera).
        cols["margin"] = self.margin[self.ccaa_idx, i].astype(np.float64)
        X = np.empty((self.S, self.F), dtype=np.float32)
        for c, name in enumerate(FEATURES):
            v = cols[name]
            if np.ndim(v) == 0:
                X[:, c] = float(v)
            else:
                X[:, c] = np.nan_to_num(np.asarray(v, dtype=np.float32),
                                        nan=0.0, posinf=0.0, neginf=0.0)
        return X


def load_cache(path: Path, fuel: str):
    """Carga la caché compacta y devuelve (P, fechas, ids, meta, coords)."""
    z = np.load(path, allow_pickle=False)
    dates = [str(x) for x in z["dates"]]
    sids = [str(x) for x in z["sids"]]
    key = "P_g95" if fuel == "g95e5" else "P_diesel"
    P = z[key]
    meta = {
        "prov": z["prov"], "ccaa": z["ccaa"], "brand": z["brand"],
        "segment": z["segment"], "brands": [str(x) for x in z["brands"]],
    }
    coords = {}
    for j, sid in enumerate(sids):
        lat, lng = float(z["lat"][j]), float(z["lng"][j])
        if np.isfinite(lat) and np.isfinite(lng):
            coords[sid] = (lat, lng)
    return P, dates, sids, meta, coords
