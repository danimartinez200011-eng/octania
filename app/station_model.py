"""Modelo por gasolinera: cada estación con sus propios números.

Descarga y guarda los volcados diarios del Ministerio (precios vigentes a las
23:59 de cada día) y saca de ahí las señales de cada estación: su hueco frente a
la media de su provincia, de su comunidad y de las gasolineras cercanas, cómo se
ha movido en los últimos días, cuánto lleva sin cambiar el precio, su marca y la
presión de sus competidores.

Con eso, la previsión de cada gasolinera no es la misma para todas: es su precio
de hoy más el cambio previsto de su zona más una corrección propia, pequeña y
medida con datos reales (`data/station_model.json`).
"""
from __future__ import annotations

import gzip
import json
import math
import statistics
import urllib.request

import numpy as np
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from threading import Lock

from . import brands
from .config import DATA
from .sources import MINISTRY_KEYS  # solo constantes, sin ciclo

UA = {"User-Agent": "Oraculitro/1.0 (proyecto personal, datos publicos MITECO)"}
HIST_URL = ("https://energia.serviciosmin.gob.es/ServiciosRESTCarburantes/"
            "PreciosCarburantes/EstacionesTerrestresHist/{}")
HIST_DIR = DATA / "hist"
MODEL_PATH = DATA / "station_model.json"
MAX_RESIDUAL = 0.035   # la corrección por estación nunca pasa de 3,5 céntimos
FALLBACK_GAP = 0.02    # corrección suave si el modelo no ve señal propia
FALLBACK_MAX = 0.006
HISTORY_DAYS = 90
STEP = 5e-4
NEIGHBOR_RADIUS_KM = 5.0
NEIGHBOR_K = 8

FEATURES = [
    "gap_prov", "gap_ccaa", "gap_neigh", "gap_low", "n_neigh", "frac_low",
    "chg_3", "chg_7", "chg_14", "chg_neigh1", "chg_low1",
    "ccaa_chg_1", "ccaa_chg_7", "prov_chg_1", "prov_chg_7",
    "sin_cambio", "ultimo_cambio", "vol_14", "freq_change", "p_change_dow",
    "gap_marca",
]
PRETTY = {
    "gap_prov": "hueco con su provincia",
    "gap_ccaa": "hueco con su comunidad",
    "gap_neigh": "hueco con sus vecinas",
    "gap_low": "hueco con las low-cost cercanas",
    "n_neigh": "gasolineras cerca",
    "frac_low": "proporción de low-cost cerca",
    "chg_3": "cambio propio de 3 días",
    "chg_7": "cambio propio de 7 días",
    "chg_14": "cambio propio de 14 días",
    "chg_neigh1": "cambio de vecinas ayer",
    "chg_low1": "cambio de low-cost ayer",
    "ccaa_chg_1": "cambio de su comunidad ayer",
    "ccaa_chg_7": "impulso de su comunidad 7 días",
    "prov_chg_1": "cambio de su provincia ayer",
    "prov_chg_7": "impulso de su provincia 7 días",
    "sin_cambio": "días sin cambiar",
    "ultimo_cambio": "tamaño del último cambio",
    "vol_14": "volatilidad propia",
    "freq_change": "frecuencia de cambios",
    "p_change_dow": "suele cambiar este día",
    "gap_marca": "hueco de su marca",
}


# ------------------------------------------------------------------ descarga
def _num(txt: str) -> float | None:
    if not txt:
        return None
    try:
        return float(txt.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _path(day: date) -> Path:
    return HIST_DIR / f"{day.isoformat()}.json.gz"


def _trim(payload: dict) -> dict:
    """Solo lo que hace falta: provincia, comunidad, rótulo, dirección, coordenadas y precios."""
    out: dict[str, dict] = {}
    for st in payload.get("ListaEESSPrecio", []):
        prices = {}
        for code, label in MINISTRY_KEYS.items():
            v = _num(st.get(label, ""))
            if v and 0.3 < v < 4.0:
                prices[code] = round(v, 4)
        if not prices:
            continue
        out[(st.get("IDEESS") or "").strip()] = {
            "prov": (st.get("IDProvincia") or "").strip(),
            "ccaa": (st.get("IDCCAA") or "").strip(),
            "rotulo": (st.get("Rótulo") or "").strip()[:40].upper(),
            # La dirección y el municipio se guardan para poder reconstruir el
            # volcado si algún día fallan las dos fuentes oficiales.
            "direccion": (st.get("Dirección") or "").strip(),
            "localidad": (st.get("Municipio") or "").strip(),
            "cp": (st.get("C.P.") or "").strip(),
            "horario": (st.get("Horario") or "").strip(),
            "lat": _num(st.get("Latitud", "")),
            "lng": _num(st.get("Longitud (WGS84)", "")),
            "p": prices,
        }
    return out


def load_day(day: date, force: bool = False) -> dict:
    """Precios de un día concreto, con copia local comprimida."""
    path = _path(day)
    if path.exists() and not force:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            pass
    url = HIST_URL.format(day.strftime("%d-%m-%Y"))
    try:
        from . import sources  # import local: evita un ciclo de módulos
        raw = sources._get(url, timeout=45)
        data = _trim(json.loads(raw))
    except Exception:
        return {}
    if data:
        HIST_DIR.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump(data, fh)
    return data


def sync_today(force: bool = False) -> None:
    """Guarda el volcado de hoy: el modelo necesita el precio de hoy de cada estación."""
    path = _path(date.today())
    if path.exists() and not force:
        return
    try:
        from . import sources  # import local: evita un ciclo de módulos
        raw = sources.load_dump()
        # Si el Ministerio no trae datos de hoy, no se guarda ayer como hoy.
        if sources._dump_date(raw) != date.today().isoformat():
            return
        data = _trim(raw)
    except Exception:
        return
    if not data:
        return
    HIST_DIR.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(data, fh)


def load_history(days: int = HISTORY_DAYS, force: bool = False,
                 max_downloads: int | None = None) -> dict[str, dict]:
    """{fecha: {id: datos}} de los últimos días, en orden. Usa la copia local."""
    sync_today()
    today = date.today()
    wanted = [today - timedelta(days=i) for i in range(0, days + 1)]
    missing = [d for d in wanted if force or not _path(d).exists()]
    got: dict[str, dict] = {}
    todo = missing if max_downloads is None else missing[:max_downloads]
    if todo:
        with ThreadPoolExecutor(max_workers=5) as pool:
            for d, data in zip(todo, pool.map(load_day, todo)):
                if data:
                    got[d.isoformat()] = data
    for d in wanted:
        iso = d.isoformat()
        if iso in got:
            continue
        path = _path(d)
        if not path.exists():
            continue
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                got[iso] = json.load(fh)
        except Exception:
            continue
    return dict(sorted(got.items()))


# --------------------------------------------------------------- geoespacial
def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _coords_from_current() -> dict[str, tuple[float, float]]:
    """Coordenadas de las estaciones del volcado de hoy (id -> lat, lng)."""
    try:
        from . import sources
        return {r["id"]: (r["lat"], r["lng"]) for r in sources.load_stations()
                if r.get("lat") is not None and r.get("lng") is not None}
    except Exception:
        return {}


_COORDS: dict = {"key": None, "value": {}}


def current_coords() -> dict[str, tuple[float, float]]:
    global _COORDS
    try:
        from . import sources
        rows = sources.load_stations()
        key = (rows[0]["id"] if rows else None, len(rows))
    except Exception:
        return _COORDS["value"] or {}
    if _COORDS["key"] != key:
        _COORDS["value"] = {r["id"]: (r["lat"], r["lng"]) for r in rows
                            if r.get("lat") is not None and r.get("lng") is not None}
        _COORDS["key"] = key
    return _COORDS["value"]


def build_neighbors(coords: dict[str, tuple[float, float]],
                    radius_km: float = NEIGHBOR_RADIUS_KM,
                    k: int = NEIGHBOR_K) -> dict[str, list[str]]:
    """Vecinos más cercanos de cada estación, sin contarse a sí misma.

    Rejilla de 0,05 grados (unos 5 km) y distancia Haversine exacta. Para 11.500
    estaciones tarda menos de un segundo y evita comparar todos contra todos.
    """
    cell = 0.05
    grid: dict[tuple[int, int], list[str]] = {}
    for sid, (lat, lng) in coords.items():
        cell_key = (int(math.floor(lat / cell)), int(math.floor(lng / cell)))
        grid.setdefault(cell_key, []).append(sid)
    out: dict[str, list[str]] = {}
    for sid, (lat, lng) in coords.items():
        cy, cx = int(math.floor(lat / cell)), int(math.floor(lng / cell))
        cand: list[tuple[float, str]] = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for other in grid.get((cy + dy, cx + dx), ()):
                    if other == sid:
                        continue
                    olat, olng = coords[other]
                    d = _haversine_km(lat, lng, olat, olng)
                    if d <= radius_km:
                        cand.append((d, other))
        cand.sort()
        out[sid] = [other for _d, other in cand[:k]]
    return out


# -------------------------------------------------------------------- tabla
class Table:
    """Toda la historia de las estaciones de un carburante, en columnas."""

    def __init__(self, history: dict[str, dict], fuel: str,
                 coords: dict[str, tuple[float, float]] | None = None):
        self.dates = list(history)
        self.fuel = fuel
        self.n = len(self.dates)
        self.weekdays = [date.fromisoformat(d).weekday() for d in self.dates]
        self.rows: dict[str, dict] = {}
        for i, iso in enumerate(self.dates):
            for sid, d in history[iso].items():
                row = self.rows.get(sid)
                if row is None:
                    brand, group, segment = brands.normalize(d.get("rotulo", ""))
                    row = self.rows[sid] = {
                        "prov": d["prov"], "ccaa": d["ccaa"],
                        "rotulo": d["rotulo"], "brand": brand,
                        "group": group, "segment": segment,
                        "p": [None] * self.n,
                    }
                if fuel in d["p"]:
                    row["p"][i] = d["p"][fuel]
        # Coordenadas: primero las del propio histórico (si las trae) y, si no,
        # las del volcado de hoy. Así la historia antigua también tiene vecinos.
        self.coords: dict[str, tuple[float, float]] = {}
        for iso in self.dates:
            for sid, d in history[iso].items():
                if d.get("lat") is not None and d.get("lng") is not None:
                    self.coords[sid] = (d["lat"], d["lng"])
        if coords is not None:
            for sid, c in coords.items():
                self.coords.setdefault(sid, c)
        else:
            for sid, c in current_coords().items():
                self.coords.setdefault(sid, c)
        self.neighbors = build_neighbors(self.coords)
        self._nb_cache: dict[tuple[str, int], dict] = {}
        self.sids = list(self.rows)
        self.sindex = {sid: j for j, sid in enumerate(self.sids)}
        self._matrix: np.ndarray | None = None

        self.prov_mean: list[dict[str, float]] = []
        self.ccaa_mean: list[dict[str, float]] = []
        self.brand_gap: list[dict[tuple[str, str], float]] = []
        for i in range(self.n):
            acc_p: dict[str, list[float]] = {}
            acc_c: dict[str, list[float]] = {}
            for row in self.rows.values():
                v = row["p"][i]
                if v is None:
                    continue
                acc_p.setdefault(row["prov"], []).append(v)
                acc_c.setdefault(row["ccaa"], []).append(v)
            pm = {k: sum(v) / len(v) for k, v in acc_p.items()}
            self.prov_mean.append(pm)
            self.ccaa_mean.append({k: sum(v) / len(v) for k, v in acc_c.items()})
            acc_b: dict[tuple[str, str], list[float]] = {}
            for row in self.rows.values():
                v = row["p"][i]
                if v is None or row["prov"] not in pm:
                    continue
                acc_b.setdefault((row["brand"], row["prov"]), []).append(v - pm[row["prov"]])
            self.brand_gap.append({k: sum(v) / len(v) for k, v in acc_b.items()})

    # ------------------------------------------------------------ vecinos
    def _neighbor_signal(self, sid: str, i: int) -> dict[str, float]:
        key = (sid, i)
        hit = self._nb_cache.get(key)
        if hit is not None:
            return hit
        nbs = self.neighbors.get(sid, [])
        prices: list[float] = []
        low: list[float] = []
        chg: list[float] = []
        low_chg: list[float] = []
        for nid in nbs:
            r = self.rows.get(nid)
            if r is None or i < 0 or i >= self.n:
                continue
            v = r["p"][i]
            if v is None:
                continue
            prices.append(v)
            if r["segment"] == "low_cost":
                low.append(v)
            if i > 0:
                prev = r["p"][i - 1]
                if prev is not None:
                    d = v - prev
                    chg.append(d)
                    if r["segment"] == "low_cost":
                        low_chg.append(d)
        out = {
            "mean": statistics.fmean(prices) if prices else None,
            "low_mean": statistics.fmean(low) if low else None,
            "n": len(prices),
            "frac_low": (len(low) / len(prices)) if prices else 0.0,
            "chg": statistics.fmean(chg) if chg else 0.0,
            "low_chg": statistics.fmean(low_chg) if low_chg else 0.0,
        }
        self._nb_cache[key] = out
        return out

    def nearest(self, sid: str, limit: int = 5) -> list[tuple[float, str]]:
        """Las estaciones más cercanas a una, con su distancia en km."""
        c = self.coords.get(sid)
        if not c:
            return []
        out = []
        for other, oc in self.coords.items():
            if other == sid:
                continue
            out.append((_haversine_km(c[0], c[1], oc[0], oc[1]), other))
        out.sort()
        return out[:limit]

    # ---------------------------------------------------------- matriz vectorizada
    def _rolling_sum(self, a: np.ndarray, w: int) -> np.ndarray:
        cs = np.cumsum(a, axis=1, dtype=np.float64)
        out = np.empty_like(cs)
        out[:, :w] = cs[:, :w]
        if a.shape[1] > w:
            out[:, w:] = cs[:, w:] - cs[:, :-w]
        return out

    def matrix(self) -> np.ndarray:
        """Todas las variables de todas las estaciones y días, de una vez.

        Devuelve una matriz (estaciones, días, variables). Es la misma definición
        que usa `features()`, pero calculada con NumPy para entrenar con cientos
        de miles de filas sin bucles lentos de Python.
        """
        if self._matrix is not None:
            return self._matrix
        S, T, F = len(self.sids), self.n, len(FEATURES)
        if S == 0 or T == 0:
            self._matrix = np.empty((0, 0, F), dtype=np.float32)
            return self._matrix
        P = np.array([self.rows[sid]["p"] for sid in self.sids], dtype=np.float64)
        valid = ~np.isnan(P)
        # Medias de provincia y comunidad para cada estación y día.
        PM = np.full((S, T), np.nan)
        CM = np.full((S, T), np.nan)
        for i in range(T):
            pm, cm = self.prov_mean[i], self.ccaa_mean[i]
            for j, sid in enumerate(self.sids):
                row = self.rows[sid]
                PM[j, i] = pm.get(row["prov"], np.nan)
                CM[j, i] = cm.get(row["ccaa"], np.nan)
        GM = np.zeros((S, T))
        for j, sid in enumerate(self.sids):
            row = self.rows[sid]
            key = (row["brand"], row["prov"])
            for i in range(T):
                GM[j, i] = self.brand_gap[i].get(key, 0.0)

        # Vecinos: media, low-cost, cambios y densidad.
        NB = np.full((S, T), np.nan)
        NBL = np.full((S, T), np.nan)
        NBCH = np.full((S, T), np.nan)
        NBLCH = np.full((S, T), np.nan)
        NN = np.zeros((S, T))
        FL = np.zeros((S, T))
        D = np.full_like(P, np.nan)
        D[:, 1:] = P[:, 1:] - P[:, :-1]
        low_mask = np.array([self.rows[sid]["segment"] == "low_cost" for sid in self.sids], dtype=bool)
        for j, sid in enumerate(self.sids):
            nbs = [self.sindex[x] for x in self.neighbors.get(sid, ()) if x in self.sindex]
            if not nbs:
                continue
            arr = P[nbs]
            v = ~np.isnan(arr)
            cnt = v.sum(axis=0)
            NN[j] = np.minimum(cnt, 10) / 10.0
            NB[j] = np.where(cnt > 0, np.nansum(arr, axis=0) / np.maximum(cnt, 1), np.nan)
            low = [x for x in nbs if low_mask[x]]
            if low:
                la = P[low]
                lv = ~np.isnan(la)
                lc = lv.sum(axis=0)
                FL[j] = np.where(cnt > 0, lc / np.maximum(cnt, 1), 0.0)
                NBL[j] = np.where(lc > 0, np.nansum(la, axis=0) / np.maximum(lc, 1), np.nan)
                ld = D[low]
                lw = ~np.isnan(ld)
                lwc = lw.sum(axis=0)
                NBLCH[j] = np.where(lwc > 0, np.nansum(ld, axis=0) / np.maximum(lwc, 1), np.nan)
            da = D[nbs]
            dv = ~np.isnan(da)
            dc = dv.sum(axis=0)
            NBCH[j] = np.where(dc > 0, np.nansum(da, axis=0) / np.maximum(dc, 1), np.nan)

        # Cambios y rachas por estación (sin mirar el futuro).
        since = np.zeros((S, T), dtype=np.float64)
        lastc = np.zeros((S, T), dtype=np.float64)
        for j in range(S):
            s, lc = 0, 0.0
            pj = P[j]
            for t in range(1, T):
                a, b = pj[t], pj[t - 1]
                if np.isnan(a) or np.isnan(b):
                    since[j, t] = min(s, 60)
                    lastc[j, t] = lc
                    continue
                if abs(a - b) >= STEP:
                    lc = float(a - b)
                    s = 0
                else:
                    s += 1
                since[j, t] = min(s, 60)
                lastc[j, t] = lc
        moved = (np.abs(D) >= STEP).astype(np.float64)
        moved[~valid] = 0.0
        valid_diff = valid.astype(np.float64)
        valid_diff[:, 0] = 0.0
        freq = self._rolling_sum(moved, 30) / np.maximum(self._rolling_sum(valid_diff, 30), 1)
        # Probabilidad empírica de cambiar un día de la semana concreto.
        p_dow = np.zeros((S, T), dtype=np.float64)
        wd = np.asarray(self.weekdays)
        for d in range(7):
            mask = (wd == d)
            if not mask.any():
                continue
            md = moved * mask[None, :]
            cnt_t = np.convolve(mask.astype(float), np.ones(30), mode="full")[:T]
            md_sum = self._rolling_sum(md, 30)
            p_dow[:, mask] = md_sum[:, mask] / np.maximum(cnt_t[mask][None, :], 1)
        # Volatilidad propia de los últimos 14 días.
        absd = np.abs(D)
        absd = np.nan_to_num(absd, nan=0.0)
        vol = self._rolling_sum(absd, 14) / np.maximum(self._rolling_sum(valid_diff, 14), 1)

        def shift(k: int) -> np.ndarray:
            out = np.full_like(P, np.nan)
            if k < T:
                out[:, k:] = P[:, :-k] if k else P
            return out

        def lag(k: int) -> np.ndarray:
            if k >= T:
                return P.copy()
            return np.where(np.isnan(shift(k)), P, shift(k))

        feats = {
            "gap_prov": PM - P,
            "gap_ccaa": CM - P,
            "gap_neigh": np.where(np.isnan(NB), 0.0, NB - P),
            "gap_low": np.where(np.isnan(NBL), 0.0, NBL - P),
            "n_neigh": NN,
            "frac_low": FL,
            "chg_3": P - lag(3),
            "chg_7": P - lag(7),
            "chg_14": P - lag(14),
            "chg_neigh1": np.nan_to_num(NBCH, nan=0.0),
            "chg_low1": np.nan_to_num(NBLCH, nan=0.0),
            "sin_cambio": since,
            "ultimo_cambio": lastc,
            "vol_14": vol,
            "freq_change": freq,
            "p_change_dow": p_dow,
            "gap_marca": GM,
        }
        def zone_change(A: np.ndarray, k: int) -> np.ndarray:
            out = np.full_like(A, np.nan)
            if k < T:
                out[:, k:] = A[:, :-k]
            diff = A - out
            return np.where(np.isnan(diff), 0.0, diff)

        feats.update({
            "ccaa_chg_1": zone_change(CM, 1),
            "ccaa_chg_7": zone_change(CM, 7),
            "prov_chg_1": zone_change(PM, 1),
            "prov_chg_7": zone_change(PM, 7),
        })
        X = np.stack([feats[name] for name in FEATURES], axis=2).astype(np.float32)
        # Filas sin precio o sin media de provincia/comunidad no se usan.
        bad = (~valid) | np.isnan(PM) | np.isnan(CM)
        X[bad] = np.nan
        self._matrix = X
        return X

    def feature_vector(self, sid: str, i: int) -> np.ndarray | None:
        j = self.sindex.get(sid)
        if j is None or not (7 <= i < self.n):
            return None
        v = self.matrix()[j, i]
        if not np.all(np.isfinite(v)):
            return None
        return v

    # ---------------------------------------------------------------- señales
    def features(self, sid: str, i: int) -> dict | None:
        """Variables de una estación en un día, leídas de la matriz común."""
        v = self.feature_vector(sid, i)
        if v is None:
            return None
        return {name: float(v[k]) for k, name in enumerate(FEATURES)}

    def _features_legacy(self, sid: str, i: int) -> dict | None:
        """Versión lenta anterior. Se conserva solo para comparar en pruebas."""
        row = self.rows.get(sid)
        if row is None or not (0 <= i < self.n):
            return None
        p = row["p"][i]
        if p is None:
            return None
        # Se exige algo de historia, pero sin mirar nunca más allá de i.
        if i < 7:
            return None
        pm = self.prov_mean[i]
        cm = self.ccaa_mean[i]
        if row["prov"] not in pm or row["ccaa"] not in cm:
            return None
        # Días consecutivos con el mismo precio exacto y último cambio.
        since, last = 0, 0.0
        for k in range(i, 0, -1):
            a, b = row["p"][k], row["p"][k - 1]
            if a is None or b is None:
                break
            if abs(a - b) >= STEP:
                last = a - b
                break
            since += 1
            if since >= 60:
                break
        # Cambios en los últimos 30 días y probabilidad de cambiar este día de la semana.
        changes, days = 0, 0
        same_dow, same_changes = 0, 0
        for k in range(max(1, i - 29), i + 1):
            a, b = row["p"][k], row["p"][k - 1]
            if a is None or b is None:
                continue
            days += 1
            moved = abs(a - b) >= STEP
            changes += int(moved)
            if self.weekdays[k] == self.weekdays[i]:
                same_dow += 1
                same_changes += int(moved)
        # Cambios propios en ventanas fijas (no en "número de puntos").
        def lag(k: int) -> float:
            if k < 0:
                return p
            v = row["p"][k]
            return p if v is None else float(v)

        diffs = [abs(lag(j) - lag(j - 1)) for j in range(max(1, i - 13), i + 1)]
        nb = self._neighbor_signal(sid, i)
        return {
            "gap_prov": pm[row["prov"]] - p,
            "gap_ccaa": cm[row["ccaa"]] - p,
            "gap_neigh": (nb["mean"] - p) if nb["mean"] is not None else 0.0,
            "gap_low": (nb["low_mean"] - p) if nb["low_mean"] is not None else 0.0,
            "n_neigh": min(nb["n"], 10) / 10.0,
            "frac_low": nb["frac_low"],
            "chg_3": p - lag(i - 3),
            "chg_7": p - lag(i - 7),
            "chg_14": p - lag(i - 14),
            "chg_neigh1": nb["chg"],
            "chg_low1": nb["low_chg"],
            "sin_cambio": float(min(since, 60)),
            "ultimo_cambio": last,
            "vol_14": statistics.fmean(diffs) if diffs else 0.0,
            "freq_change": (changes / days) if days else 0.0,
            "p_change_dow": (same_changes / same_dow) if same_dow else 0.0,
            "gap_marca": self.brand_gap[i].get((row["brand"], row["prov"]), 0.0),
        }


# -------------------------------------------------------------------- modelo
def load_model() -> dict:
    """Coeficientes por carburante y plazo: {fuel: {plazo: {...}}}."""
    try:
        data = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data.get("combustibles", data) if isinstance(data, dict) else {}


_CACHE: dict = {"key": None, "table": None}
_LOCK = Lock()


def table_for(fuel: str, days: int = HISTORY_DAYS) -> Table | None:
    """Tabla del carburante, en memoria mientras la historia no cambie."""
    hit = _CACHE.get("table")
    key = _CACHE.get("key")
    # Vía rápida: misma tabla de hoy ya construida; no se releen 91 volcados.
    if (hit is not None and key and key[0] == fuel and len(key[1]) >= 8
            and key[1][-1] == date.today().isoformat()):
        return hit
    hist = load_history(days, max_downloads=2)
    if len(hist) < 8:
        return None
    key = (fuel, tuple(hist))
    if _CACHE["key"] == key and _CACHE["table"] is not None:
        return _CACHE["table"]
    with _LOCK:
        if _CACHE["key"] != key:
            _CACHE["table"] = Table(hist, fuel)
            _CACHE["key"] = key
    return _CACHE["table"]


def history_stats() -> dict:
    """Cuántos volcados diarios hay guardados y de qué fechas."""
    try:
        files = sorted(HIST_DIR.glob("*.json.gz"))
    except Exception:
        files = []
    days = [p.name[:10] for p in files]
    return {"dias": len(days), "desde": days[0] if days else None,
            "hasta": days[-1] if days else None}


def _default_band(horizon: int) -> tuple[float, float]:
    if horizon <= 1:
        return (-0.015, 0.015)
    if horizon <= 3:
        return (-0.022, 0.022)
    if horizon <= 7:
        return (-0.040, 0.040)
    return (-0.060, 0.060)


def apply(bundle: dict, fuel: str, horizon: int, change: float,
          rows: list[dict]) -> dict:
    """Pone a cada gasolinera su previsión propia.

    `rows` trae, por estación: id, price, ine (provincia) y rotulo. Sin modelo
    entrenado o sin historia, la previsión es la de la zona más una parte
    pequeña del hueco con su provincia: nunca se inventa una corrección.
    """
    model = (bundle or {}).get(fuel, {}).get(str(horizon)) or {}
    coefs = model.get("coef") or {}
    medias = model.get("media") or {}
    sd = model.get("sd") or {}
    # Si el modelo no tiene señal propia (coeficientes a cero), se usa una
    # corrección suave por hueco con la provincia. Así cada gasolinera mantiene
    # una previsión distinta, sin inventar una corrección grande.
    activo = any(abs(float(v)) > 1e-9 for v in coefs.values())
    table = table_for(fuel) if coefs else None
    last = table.n - 1 if table else -1
    usado = 0
    q10 = float(model.get("resid_q05", model.get("resid_q10", _default_band(horizon)[0])))
    q90 = float(model.get("resid_q95", model.get("resid_q90", _default_band(horizon)[1])))
    thr = 0.003 if horizon <= 3 else 0.006
    for r in rows:
        adj = 0.0
        f = table.features(r["id"], last) if table else None
        if f is not None:
            if activo:
                adj = sum(coefs.get(name, 0.0) *
                          ((f[name] - medias.get(name, 0.0)) / (sd.get(name) or 1.0))
                          for name in FEATURES)
            else:
                adj = max(-FALLBACK_MAX, min(FALLBACK_MAX,
                                             FALLBACK_GAP * f.get("gap_prov", 0.0)))
            usado += 1
        else:
            adj = max(-FALLBACK_MAX, min(FALLBACK_MAX,
                                         FALLBACK_GAP * r.get("gap_prov", 0.0)))
        adj = max(-MAX_RESIDUAL, min(MAX_RESIDUAL, adj))
        pred = max(0.3, r["price"] + change + adj)
        r["adj"] = round(adj, 4)
        r["pred"] = round(pred, 4)
        r["pred_lo"] = round(max(0.3, pred + q10), 3)
        r["pred_hi"] = round(pred + q90, 3)
        r["band_width"] = round(r["pred_hi"] - r["pred_lo"], 3)
        conf = 92 if r["band_width"] <= 0.015 else (80 if r["band_width"] <= 0.03 else 62)
        r["confidence"] = conf
        r["confidence_label"] = "Alta" if conf >= 90 else ("Media" if conf >= 75 else "Baja")
        r["pred_change"] = round(pred - r["price"], 4)
        r["pred_pct"] = round((pred / r["price"] - 1) * 100, 2)
        r["pred_expected"] = r["pred"]
        r["expected_change"] = r["pred_change"]
        r["expected_pct"] = r["pred_pct"]
        delta = abs(r["pred_change"])
        delta_txt = f"{delta:.3f}".replace(".", ",")
        saving_txt = f"{delta * 50:.2f}".replace(".", ",")
        if r["pred_change"] > thr:
            r["direction"] = "sube"
            r["recommendation"] = {
                "action": "reposta", "label": "Reposta hoy",
                "text": f"Se espera una subida de {delta_txt} €/L. "
                        "Llenar un depósito de 50 L hoy puede ahorrar unos "
                        f"{saving_txt} €.",
            }
        elif r["pred_change"] < -thr:
            r["direction"] = "baja"
            r["recommendation"] = {
                "action": "espera", "label": "Espera si puedes",
                "text": f"Se espera una bajada de {delta_txt} €/L. "
                        "Si puedes, reposta más adelante.",
            }
        else:
            r["direction"] = "igual"
            r["recommendation"] = {
                "action": "igual", "label": "Se queda igual",
                "text": "El cambio previsto es pequeño. No merece la pena cambiar el plan.",
            }
        if table is not None:
            seg = table.rows.get(r["id"]) or {}
            r["brand"] = seg.get("brand") or brands.normalize(r.get("rotulo", ""))[0]
            r["segment"] = seg.get("segment") or brands.normalize(r.get("rotulo", ""))[2]
        else:
            r["brand"], _g, r["segment"] = brands.normalize(r.get("rotulo", ""))
    return {"con_modelo": bool(coefs) and table is not None,
            "estaciones_con_modelo": usado,
            "modelo_dias": table.n if table else 0}
