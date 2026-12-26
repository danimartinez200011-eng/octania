"""Descarga y cachea las fuentes de datos gratuitas.

- Precios oficiales (MITECO) agregados: puntomuerto.es/api (sin clave)
- Brent y EUR/USD: FRED (sin clave)
- Noticias: 12 medios con RSS abierto + 12 búsquedas de Google News (sin clave)
"""
from __future__ import annotations

import gzip
import json
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from .config import CACHE_HOURS, CCAA, DATA, FUELS, NEWS_MAX_AGE_H, PROVINCES

UA = {"User-Agent": "Oraculitro/1.0 (proyecto personal, datos publicos MITECO)"}
SERIE_URL = "https://puntomuerto.es/api/gasolineras/serie"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"

NEWS_QUERIES = [
    "precio gasolina España",
    "precio diésel España carburantes",
    "petróleo Brent precio barril",
    "OPEP producción petróleo",
    "gasolineras precio carburante España",
    "precio carburante hoy España",
    "subida gasolina diésel",
    "huelga transporte carburantes",
    "impuesto carburante España",
    "refinería petróleo España",
    "Repsol Cepsa precios combustible",
    "gasóleo calefacción precio",
]

# Medios que publican RSS abierto (sin clave ni registro).
NEWS_FEEDS = [
    ("Expansión", "https://e00-expansion.uecdn.es/rss/economia.xml"),
    ("El País", "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/economia/portada"),
    ("Europa Press", "https://www.europapress.es/rss/rss.aspx?ch=0005"),
    ("ABC", "https://www.abc.es/rss/feeds/abc_Economia.xml"),
    ("La Vanguardia", "https://www.lavanguardia.com/rss/economia.xml"),
    ("20minutos", "https://www.20minutos.es/rss/economia/"),
    ("El Confidencial", "https://www.elconfidencial.com/rss/economia.xml"),
    ("elDiario.es", "https://www.eldiario.es/rss/economia/"),
    ("BolsaMania", "https://www.bolsamania.com/rss/noticias.xml"),
    ("Investing", "https://es.investing.com/rss/news_11.rss"),
    ("Investing materias primas", "https://es.investing.com/rss/news_14.rss"),
    ("OilPrice", "https://oilprice.com/rss/main"),
]

# Titulares de otros países que no afectan al precio en España.
# (Ojo: "OilPrice" es en inglés y habla de crudo, no de países concretos.)
NEWS_BLOCK = (
    "perú", "peru", "méxico", "mexico", "lima", "bogotá", "colombia", "argentina",
    "chile", "brasil", "venezuela", "ecuador", "bolivia", "cuba", "california",
    "estados unidos hoy", "india", "filipinas", "nigeria", "sudáfrica",
)


def _relevant(title: str) -> bool:
    low = title.lower()
    return not any(b in low for b in NEWS_BLOCK)


# ---------------------------------------------------------------- utilidades
def _get(url: str, timeout: int = 40) -> bytes:
    """Descarga una URL. Usa curl con IPv4 si existe y, si no, urllib.

    Algunos servidores (FRED, por ejemplo) tardan o fallan por IPv6 desde
    según qué red. curl -4 resuelve el problema y además permite un límite de
    tiempo limpio. Si curl no está instalado (por ejemplo, en un contenedor
    mínimo), se usa urllib como siempre.
    """
    try:
        proc = subprocess.run(
            ["curl", "-4", "-fsSL", "--max-time", str(max(1, int(timeout))),
             "-A", UA["User-Agent"], url],
            capture_output=True, timeout=timeout + 8,
        )
    except FileNotFoundError:
        proc = None
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Tiempo de espera agotado al descargar {url}") from exc
    if proc is not None:
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout
        raise RuntimeError(f"curl devolvió el código {proc.returncode} para {url}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _fresh(path: Path, hours: float) -> bool:
    if not path.exists():
        return False
    return (time.time() - path.stat().st_mtime) < hours * 3600


# ------------------------------------------------------- serie de precios
def series_path(ambito: str, ambito_id: str | None) -> Path:
    name = "serie_nacional.json" if ambito == "nacional" else f"serie_{ambito}_{ambito_id}.json"
    return DATA / name


def load_series(ambito: str = "nacional", ambito_id: str | None = None, force: bool = False) -> dict:
    path = series_path(ambito, ambito_id)
    if force or not _fresh(path, CACHE_HOURS):
        params = {"ambito": ambito, "dias": 8000}
        if ambito in ("ccaa", "provincia"):
            params["ambitoId"] = ambito_id or ""
        url = f"{SERIE_URL}?{urllib.parse.urlencode(params)}"
        try:
            raw = _get(url)
            json.loads(raw)  # valida
            path.write_bytes(raw)
        except Exception:
            if not path.exists():
                raise RuntimeError("No se pudo descargar la serie de precios y no hay copia local.")
    return json.loads(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------------- FRED
def _fred_fresh(path: Path) -> bool:
    """¿La copia de FRED es reciente de verdad? (no basta con la fecha del archivo)."""
    if not _fresh(path, CACHE_HOURS):
        return False
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return False
    for line in reversed(lines[1:]):
        parts = line.split(",")
        if len(parts) >= 2 and parts[1].strip() not in ("", ".", "NA"):
            try:
                last = date.fromisoformat(parts[0].strip())
            except ValueError:
                return False
            return (date.today() - last).days <= 7
    return False


def load_fred(series_id: str, force: bool = False) -> list[tuple[str, float]]:
    path = DATA / f"{series_id}.csv"
    if force or not _fred_fresh(path):
        try:
            path.write_bytes(_get(FRED_URL.format(series_id)))
        except Exception:
            if not path.exists():
                raise RuntimeError(f"No se pudo descargar {series_id}.")
    rows: list[tuple[str, float]] = []
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        parts = line.split(",")
        if len(parts) < 2:
            continue
        d, v = parts[0].strip(), parts[1].strip()
        if not v or v in (".", "NA"):
            continue
        try:
            rows.append((d, float(v)))
        except ValueError:
            continue
    return rows


# --------------------------------------------------------- precio de hoy (MITECO)
MINISTRY_URL = "https://energia.serviciosmin.gob.es/ServiciosRESTCarburantes/PreciosCarburantes/EstacionesTerrestres/"
MINISTRY_KEYS = {
    "g95e5": "Precio Gasolina 95 E5",
    "g98e5": "Precio Gasolina 98 E5",
    "gasoleo-a": "Precio Gasoleo A",
    "gasoleo-premium": "Precio Gasoleo Premium",
}


def _num(txt: str) -> float | None:
    if not txt:
        return None
    try:
        return float(txt.replace(".", "").replace(",", "."))
    except ValueError:
        return None


_DUMP_LOCK = threading.Lock()
_NEWS_LOCK = threading.Lock()


def _dump_ok(raw) -> bool:
    """¿El volcado trae estaciones de verdad?"""
    return isinstance(raw, dict) and len(raw.get("ListaEESSPrecio") or []) > 100


def _dump_from_hist() -> dict | None:
    """Último histórico guardado, con el mismo formato que el volcado oficial."""
    from .station_model import HIST_DIR

    def num(v) -> str | None:
        return None if v is None else f"{float(v):.5f}".replace(".", ",")

    try:
        files = sorted(HIST_DIR.glob("*.json.gz"))
    except Exception:
        return None
    # Días antiguos del histórico no guardaban dirección ni municipio. Si al
    # día elegido le faltan, se completan con el histórico más reciente que
    # sí los tenga (así nunca se pierden en la web).
    addr: dict[str, dict] = {}
    newer = list(reversed(files))[:10]
    for path in newer:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                day = json.load(fh)
        except Exception:
            continue
        if not isinstance(day, dict) or len(day) < 100:
            continue
        for sid, d in day.items():
            if sid not in addr and any(d.get(k) for k in
                                       ("localidad", "direccion", "cp", "horario")):
                addr[sid] = d
    for path in reversed(files):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                day = json.load(fh)
        except Exception:
            continue
        if not isinstance(day, dict) or len(day) < 100:
            continue
        items = []
        for sid, d in day.items():
            extra = addr.get(sid) or {}
            def field(key: str) -> str:
                return (d.get(key) or extra.get(key) or "").strip()
            item = {
                "IDEESS": sid,
                "Rótulo": d.get("rotulo", ""),
                "Dirección": field("direccion"),
                "Municipio": field("localidad"),
                "C.P.": field("cp"),
                "IDProvincia": d.get("prov", ""),
                "IDCCAA": d.get("ccaa", ""),
                "Horario": field("horario"),
                "Latitud": num(d.get("lat")),
                "Longitud (WGS84)": num(d.get("lng")),
            }
            for code, label in MINISTRY_KEYS.items():
                v = (d.get("p") or {}).get(code)
                if v is not None:
                    item[label] = f"{float(v):.3f}".replace(".", ",")
            items.append(item)
        try:
            fecha = date.fromisoformat(path.name[:10]).strftime("%d/%m/%Y") + " 23:59:59"
        except Exception:
            fecha = path.name[:10]
        return {"Fecha": fecha, "ListaEESSPrecio": items, "ResultadoConsulta": "OK"}
    return None


def load_dump(force: bool = False) -> dict:
    """Volcado oficial completo: todas las estaciones con sus precios de hoy.

    Si el Ministerio devuelve una lista vacía o falla la red, se usa el último
    volcado bueno y, si no hay, el último histórico guardado. Así la web sigue
    funcionando con los precios conocidos.
    """
    path = DATA / "dump.json"
    if not force and _fresh(path, 2.0):
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            if _dump_ok(cached):
                return cached
        except Exception:
            pass
    with _DUMP_LOCK:
        if not force and _fresh(path, 2.0):
            try:
                cached = json.loads(path.read_text(encoding="utf-8"))
                if _dump_ok(cached):
                    return cached
            except Exception:
                pass
        raw = None
        try:
            data = _get(MINISTRY_URL, timeout=30)
            parsed = json.loads(data)
            if _dump_ok(parsed):
                path.write_bytes(data)
                raw = parsed
        except Exception:
            raw = None
        if raw is None:
            # El REST del Ministerio no siempre es accesible desde fuera de
            # España (GitHub Actions, por ejemplo). El Geoportal publica la
            # misma hoja oficial horaria y sí responde.
            try:
                from . import geoportal
                parsed = geoportal.fetch_dump()
                if _dump_ok(parsed):
                    path.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
                    raw = parsed
            except Exception:
                raw = None
        if raw is None:
            try:
                if path.exists():
                    old = json.loads(path.read_text(encoding="utf-8"))
                    if _dump_ok(old):
                        return old
            except Exception:
                pass
            raw = _dump_from_hist()
            if raw is None:
                raise RuntimeError("No se pudo descargar el listado de estaciones del Ministerio "
                                   "ni hay copia local.")
            try:
                path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
    return raw


def _dump_date(raw: dict) -> str:
    fecha_txt = raw.get("Fecha", "")
    try:
        return datetime.strptime(fecha_txt.split(" ")[0], "%d/%m/%Y").date().isoformat()
    except Exception:
        return date.today().isoformat()


def _current_ok(cur) -> bool:
    return bool(isinstance(cur, dict) and cur.get("disponible")
                and cur.get("estaciones", 0) > 0 and cur.get("national"))


def load_current(force: bool = False) -> dict:
    """Media de hoy por ámbito: España, cada comunidad y cada provincia."""
    path = DATA / "current.json"
    if not force and _fresh(path, 2.0):
        try:
            cur = json.loads(path.read_text(encoding="utf-8"))
            if _current_ok(cur):
                return cur
        except Exception:
            pass
    try:
        raw = load_dump(force=force)
    except Exception:
        if path.exists():
            try:
                cur = json.loads(path.read_text(encoding="utf-8"))
                if _current_ok(cur):
                    return cur
            except Exception:
                pass
        return {"disponible": False}

    sums: dict[str, float] = {k: 0.0 for k in MINISTRY_KEYS}
    counts: dict[str, int] = {k: 0 for k in MINISTRY_KEYS}
    zones: dict[str, dict[str, tuple[dict[str, float], dict[str, int]]]] = {
        "provinces": {}, "ccaa": {}}
    stations = 0
    for st in raw.get("ListaEESSPrecio", []):
        stations += 1
        ids = (("ccaa", (st.get("IDCCAA") or "").strip()),
               ("provinces", (st.get("IDProvincia") or "").strip()))
        for code, key in MINISTRY_KEYS.items():
            v = _num(st.get(key, ""))
            if not v or not (0.3 < v < 4.0):
                continue
            sums[code] += v
            counts[code] += 1
            for zone, zid in ids:
                if not zid:
                    continue
                acc_s, acc_c = zones[zone].setdefault(
                    zid, ({k: 0.0 for k in MINISTRY_KEYS}, {k: 0 for k in MINISTRY_KEYS}))
                acc_s[code] += v
                acc_c[code] += 1

    def means(zone: str, minimum: int) -> dict[str, dict[str, float]]:
        out = {}
        for zid, (acc_s, acc_c) in zones[zone].items():
            got = {k: round(acc_s[k] / acc_c[k], 4) for k in MINISTRY_KEYS if acc_c[k] >= minimum}
            if got:
                out[zid] = got
        return out

    out = {
        "disponible": True,
        "fecha": _dump_date(raw),
        "estaciones": stations,
        "national": {k: round(sums[k] / counts[k], 4) for k in sums if counts[k] > 50},
        "provinces": means("provinces", 5),
        "ccaa": means("ccaa", 5),
    }
    if _current_ok(out):
        path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


_STATIONS: dict = {"key": None, "rows": []}


def load_stations(force: bool = False) -> list[dict]:
    """Todas las gasolineras de España con sus precios de hoy (MITECO).

    Es dato público: nombre, dirección, municipio, coordenadas y precio de cada
    carburante. Se devuelve ya limpio, con números en vez de comas.
    """
    raw = load_dump(force=force)
    key = (raw.get("Fecha"), len(raw.get("ListaEESSPrecio", [])))
    if _STATIONS["key"] == key and _STATIONS["rows"] and not force:
        return _STATIONS["rows"]
    rows: list[dict] = []
    for st in raw.get("ListaEESSPrecio", []):
        prices = {}
        for code, label in MINISTRY_KEYS.items():
            v = _num(st.get(label, ""))
            if v and 0.3 < v < 4.0:
                prices[code] = round(v, 3)
        if not prices:
            continue
        lat = _num(st.get("Latitud", ""))
        lng = _num(st.get("Longitud (WGS84)", ""))
        # Algunas estaciones vienen con (0, 0) o sin coordenadas: no sirven
        # para el mapa ni para buscar gasolineras cercanas.
        if lat is None or lng is None or (abs(lat) < 0.01 and abs(lng) < 0.01):
            lat = lng = None
        rows.append({
            "id": (st.get("IDEESS") or "").strip(),
            "rotulo": (st.get("Rótulo") or "").strip(),
            "direccion": (st.get("Dirección") or "").strip(),
            "localidad": (st.get("Municipio") or "").strip(),
            "cp": (st.get("C.P.") or "").strip(),
            "provincia": (st.get("IDProvincia") or "").strip(),
            "ccaa": (st.get("IDCCAA") or "").strip(),
            "horario": (st.get("Horario") or "").strip(),
            "lat": lat,
            "lng": lng,
            "prices": prices,
        })
    _STATIONS["key"] = key
    _STATIONS["rows"] = rows
    return rows


EXT_PATH = DATA / "series_ext.json"


def _series_last_date() -> date | None:
    """Último día de la serie base descargada (nacional)."""
    try:
        payload = json.loads((DATA / "serie_nacional.json").read_text(encoding="utf-8"))
        puntos = payload["series"][0]["puntos"]
        return date.fromisoformat(puntos[-1]["dia"])
    except Exception:
        return None


def build_series_extension() -> dict | None:
    """Calcula la media diaria real por ámbito desde los volcados guardados.

    La serie histórica de puntomuerto.es puede quedarse atrasada unos días.
    Los volcados diarios del Ministerio (data/hist) sí se actualizan cada día.
    Aquí se calculan sus medias oficiales por España, comunidad y provincia
    para alargar la serie con datos reales, sin inventar una recta.
    """
    from .station_model import HIST_DIR  # import local: evita un ciclo

    last = _series_last_date()
    if last is None:
        return None
    files = []
    for p in sorted(HIST_DIR.glob("*.json.gz")):
        try:
            d = date.fromisoformat(p.name[:10])
        except ValueError:
            continue
        if d >= last:
            files.append((d, p))
    if not files:
        return None
    codes = list(MINISTRY_KEYS)
    dates: list[str] = []
    nat: dict[str, list] = {c: [] for c in codes}
    ccaa_out: dict[str, dict[str, list]] = {}
    prov_out: dict[str, dict[str, list]] = {}
    for d, path in files:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                day = json.load(fh)
        except Exception:
            continue
        sums_nat = {c: 0.0 for c in codes}
        cnt_nat = {c: 0 for c in codes}
        sums_z: dict[tuple[str, str], dict[str, float]] = {}
        cnt_z: dict[tuple[str, str], dict[str, int]] = {}
        for st in day.values():
            prov = str(st.get("prov") or "")
            cc = str(st.get("ccaa") or "")
            pr = st.get("p") or {}
            for c in codes:
                v = pr.get(c)
                if v is None:
                    continue
                sums_nat[c] += float(v)
                cnt_nat[c] += 1
                for kind, zid in (("ccaa", cc), ("prov", prov)):
                    if not zid:
                        continue
                    acc = sums_z.setdefault((kind, zid), {k: 0.0 for k in codes})
                    cnt = cnt_z.setdefault((kind, zid), {k: 0 for k in codes})
                    acc[c] += float(v)
                    cnt[c] += 1
        if not any(cnt_nat[c] > 0 for c in codes):
            continue
        dates.append(d.isoformat())
        for c in codes:
            nat[c].append(round(sums_nat[c] / cnt_nat[c], 4) if cnt_nat[c] > 0 else None)
        for (kind, zid), acc in sums_z.items():
            cnt = cnt_z[(kind, zid)]
            dest = (ccaa_out.setdefault(zid, {c: [] for c in codes}) if kind == "ccaa"
                    else prov_out.setdefault(zid, {c: [] for c in codes}))
            for _ in range(len(dest[codes[0]]), len(dates) - 1):
                for c in codes:
                    dest[c].append(None)
            for c in codes:
                minimum = 5 if kind == "ccaa" else 3
                dest[c].append(round(acc[c] / cnt[c], 4) if cnt[c] >= minimum else None)
        for dest in list(ccaa_out.values()) + list(prov_out.values()):
            if len(dest[codes[0]]) < len(dates):
                for c in codes:
                    dest[c].append(None)
    ext = {"dates": dates, "national": nat, "ccaa": ccaa_out, "provinces": prov_out}
    try:
        EXT_PATH.write_text(json.dumps(ext, ensure_ascii=False, separators=(",", ":")),
                            encoding="utf-8")
    except Exception:
        pass
    return ext


def extend_with_hist(al: dict, scope: str = "nacional", zona: str | None = None) -> dict:
    """Alarga la serie con las medias diarias reales guardadas en data/hist."""
    import numpy as np

    try:
        ext = json.loads(EXT_PATH.read_text(encoding="utf-8"))
        ext_dates = ext.get("dates") or []
    except Exception:
        return al
    if not ext_dates or not al.get("dates"):
        return al
    last = al["dates"][-1]
    take = [i for i, d in enumerate(ext_dates) if date.fromisoformat(d) > last]
    if not take:
        return al
    code_zone = None
    if scope == "ccaa" and zona in CCAA:
        code_zone = CCAA[zona][1]
    elif scope == "provincia" and zona in PROVINCES:
        code_zone = PROVINCES[zona][1]
    prices: dict[str, object] = {}
    for code, arr in al["prices"].items():
        series = None
        if scope == "nacional":
            series = (ext.get("national") or {}).get(code)
        elif scope == "ccaa":
            series = ((ext.get("ccaa") or {}).get(code_zone) or {}).get(code)
        elif scope == "provincia":
            series = ((ext.get("provinces") or {}).get(code_zone) or {}).get(code)
        new = list(arr)
        for i in take:
            v = series[i] if (series is not None and i < len(series)) else None
            if v is None:
                v = new[-1] if new else arr[-1]
            new.append(float(v))
        prices[code] = np.asarray(new, dtype=float)
    gap = len(take)
    b = np.concatenate([al["brent"], np.repeat(al["brent"][-1], gap)])
    e = np.concatenate([al["eurusd"], np.repeat(al["eurusd"][-1], gap)])
    return {
        "dates": al["dates"] + [date.fromisoformat(ext_dates[i]) for i in take],
        "prices": prices, "brent": b, "eurusd": e,
        "live_date": ext_dates[take[-1]],
    }


def augment(al: dict, current: dict, ine: str | None = None,
            ccaa: str | None = None) -> dict:
    """Extiende la serie hasta hoy usando la media oficial del día.

    Los días que faltan entre el último dato de la serie y hoy se rellenan con
    interpolación lineal entre ambos extremos conocidos.
    """
    import numpy as np

    if not current.get("disponible"):
        return al
    try:
        last = date.fromisoformat(current["fecha"])
    except Exception:
        return al
    if not al["dates"] or last <= al["dates"][-1]:
        return al

    gap = (last - al["dates"][-1]).days
    if gap > 45:  # demasiado hueco: no inventamos una recta
        return al
    new_dates = [al["dates"][-1] + timedelta(days=i) for i in range(1, gap + 1)]
    ratio = {}
    nat: dict = {}
    if ccaa:
        nat = (current.get("ccaa", {}) or {}).get(ccaa, {})
    if not nat and ine:
        nat = (current.get("provinces", {}) or {}).get(ine, {})
    if not nat:
        nat = current.get("national", {})
    for code, arr in al["prices"].items():
        if code in nat and arr[-1] > 0:
            ratio[code] = nat[code] / float(arr[-1])
        else:
            ratio[code] = 1.0

    prices = {}
    for code, arr in al["prices"].items():
        end = float(arr[-1]) * ratio[code]
        steps = np.linspace(float(arr[-1]), end, gap + 1)[1:]
        prices[code] = np.concatenate([arr, steps])
    b = np.concatenate([al["brent"], np.repeat(al["brent"][-1], gap)])
    e = np.concatenate([al["eurusd"], np.repeat(al["eurusd"][-1], gap)])
    return {"dates": al["dates"] + new_dates, "prices": prices, "brent": b, "eurusd": e,
            "live_date": current["fecha"]}


# ---------------------------------------------------------------- noticias
UP_WORDS = {
    "sube": 1.0, "subida": 1.0, "suben": 1.0, "repunta": 1.0, "repunte": 1.0,
    "alza": 1.0, "encarece": 1.2, "encarecimiento": 1.2, "máximo": 0.8,
    "maximo": 0.8, "tensión": 1.0, "tension": 1.0, "conflicto": 1.0,
    "guerra": 1.2, "ataque": 1.2, "sanciones": 1.0, "embargo": 1.2,
    "recorta": 0.8, "recorte": 0.8, "huelga": 0.8, "arancel": 0.8,
    "escasez": 1.0, "dispara": 1.2, "se dispara": 1.2,
}
DOWN_WORDS = {
    "baja": 1.0, "bajan": 1.0, "bajada": 1.0, "caída": 1.0, "caida": 1.0,
    "cae": 1.0, "caen": 1.0, "desploma": 1.2, "desplome": 1.2,
    "desciende": 0.9, "abarata": 1.0, "mínimo": 0.8, "minimo": 0.8,
    "tregua": 1.0, "alto el fuego": 1.2, "exceso de oferta": 1.2,
    "aumenta la producción": 1.0, "rebaja": 0.9, "alivio": 0.8,
}
EXTRA_TAGS = ["OPEP", "Brent", "Ucrania", "Irán", "Israel", "impuestos", "IVA"]

# Titulares que de verdad hablan de carburante. Los demás pesan mucho menos.
ENERGY_WORDS = (
    "gasolina", "gasolinas", "diesel", "diésel", "gasoleo", "gasóleo",
    "carburante", "carburantes", "combustible", "combustibles", "gasolinera",
    "gasolineras", "petroleo", "petróleo", "crudo", "brent", "barril", "opep",
    "refineria", "refinería", "refino", "gasoil", "surtidor", "repostar",
    "fuel", "oil", "diesel", "gasoline", "crude", "barrel", "refinery",
)


def _focus(title: str) -> int:
    low = " " + title.lower() + " "
    return sum(1 for w in set(ENERGY_WORDS) if w in low)


UP_EN = {"rise": 1.0, "rises": 1.0, "surge": 1.2, "jump": 1.0, "climb": 0.8,
         "cut": 1.0, "sanctions": 1.0, "war": 1.2, "shortage": 1.0, "record": 0.6}
DOWN_EN = {"fall": 1.0, "falls": 1.0, "plunge": 1.2, "drop": 1.0, "slump": 1.0,
           "slide": 0.9, "glut": 1.2, "ceasefire": 1.2, "output increase": 1.0}


def _score_text(text: str) -> tuple[float, list[str]]:
    low = " " + text.lower() + " "
    up = sum(w for k, w in UP_WORDS.items() if f" {k} " in low)
    up += sum(w for k, w in UP_EN.items() if f" {k} " in low)
    down = sum(w for k, w in DOWN_WORDS.items() if f" {k} " in low)
    down += sum(w for k, w in DOWN_EN.items() if f" {k} " in low)
    tags = [t for t in EXTRA_TAGS if t.lower() in low]
    return round(up - down, 3), tags


def _norm_title(title: str) -> str:
    """Clave para no repetir el mismo titular en dos medios (sin tildes)."""
    import unicodedata

    low = unicodedata.normalize("NFKD", title.lower())
    low = "".join(ch for ch in low if not unicodedata.combining(ch))
    low = re.sub(r"[^a-z0-9ñ ]+", " ", low)
    return re.sub(r"\s+", " ", low).strip()[:90]


ATOM = "{http://www.w3.org/2005/Atom}"


def _when(text: str, now: datetime) -> datetime:
    text = (text or "").strip()
    if not text:
        return now
    try:
        when = parsedate_to_datetime(text)
    except Exception:
        try:
            when = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except Exception:
            return now
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def parse_feed(raw: bytes, name: str, now: datetime) -> list[dict]:
    """Titulares de un RSS o un Atom. Sirve para cualquier medio."""
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return []
    out = []
    for it in list(root.iter("item")) + list(root.iter(f"{ATOM}entry")):
        title = (it.findtext("title") or it.findtext(f"{ATOM}title") or "").strip()
        title = re.sub(r"<[^>]+>", " ", title)
        title = re.sub(r"\s+", " ", title).strip()
        if not title:
            continue
        link = (it.findtext("link") or "").strip()
        if not link:
            el = it.find(f"{ATOM}link")
            link = (el.get("href") if el is not None else "") or ""
        pub = (it.findtext("pubDate") or it.findtext(f"{ATOM}published")
               or it.findtext(f"{ATOM}updated") or "")
        source = name
        if name == "Google News" and " - " in title:
            source = title.rsplit(" - ", 1)[-1][:60]
        out.append({"title": title[:220], "link": link.strip(),
                    "published_at": _when(pub, now).isoformat(), "source": source})
    return out


def _feed_urls() -> list[tuple[str, str]]:
    """RSS de cada medio más una búsqueda de Google News por cada tema."""
    urls = list(NEWS_FEEDS)
    for q in NEWS_QUERIES:
        urls.append(("Google News", "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": q, "hl": "es", "gl": "ES", "ceid": "ES:es"})))
    return urls


def news_fetched_at() -> str | None:
    """Hora real en que se descargaron los titulares guardados."""
    path = DATA / "news.json"
    if not path.exists():
        return None
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(
        timespec="seconds")


def _fetch_news_items() -> list[dict]:
    """Descarga y limpia los titulares de todos los medios abiertos."""
    from concurrent.futures import ThreadPoolExecutor

    now = datetime.now(timezone.utc)
    urls = _feed_urls()

    def fetch(pair: tuple[str, str]) -> tuple[str, list[dict]]:
        name, url = pair
        try:
            return name, parse_feed(_get(url, timeout=20), name, now)
        except Exception:
            return name, []

    raw: list[dict] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for _name, got in pool.map(fetch, urls):
            raw.extend(got)

    items: list[dict] = []
    seen: set[str] = set()
    for it in raw:
        title = it["title"]
        if not _relevant(title):
            continue
        key = _norm_title(title)
        if not key or key in seen:
            continue
        when = _when(it["published_at"], now)
        if now - when > timedelta(days=4):
            continue
        seen.add(key)
        score, tags = _score_text(title)
        it["published_at"] = when.isoformat()
        it["score"] = score
        it["tags"] = tags
        items.append(it)

    items.sort(key=lambda x: x["published_at"], reverse=True)
    return items[:250]


def load_news(force: bool = False) -> list[dict]:
    """Junta titulares de todos los medios abiertos, sin repetir.

    Si la descarga falla o vuelve vacía, se conservan los titulares anteriores:
    una caída de red nunca deja la prensa en blanco.
    """
    path = DATA / "news.json"
    if not force and _fresh(path, NEWS_MAX_AGE_H):
        return json.loads(path.read_text(encoding="utf-8"))
    with _NEWS_LOCK:
        if not force and _fresh(path, NEWS_MAX_AGE_H):
            return json.loads(path.read_text(encoding="utf-8"))
        items = _fetch_news_items()
        if not items and path.exists():
            try:
                old = json.loads(path.read_text(encoding="utf-8"))
                if old:
                    return old
            except Exception:
                pass
        path.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        return items


def news_signal(items: list[dict]) -> dict:
    """Señal de noticias del día, en [-1, 1].

    Pesa más el titular reciente y el que habla de carburante o crudo. Un
    periódico que habla de vivienda mueve poco la gasolina, y así debe ser.
    """
    if not items:
        return {"score": 0.0, "n": 0, "up": 0, "down": 0, "energy": 0}
    now = datetime.now(timezone.utc)
    num = den = 0.0
    up = down = energy = breaking = 0
    latest: datetime | None = None
    for it in items:
        try:
            when = datetime.fromisoformat(it["published_at"])
        except Exception:
            when = now
        hours = max((now - when).total_seconds() / 3600.0, 0.0)
        if latest is None or when > latest:
            latest = when
        w = 1.0 / (1.0 + hours / 24.0)
        hits = _focus(it.get("title", ""))
        if hits:
            energy += 1
            w *= min(3.0, 1.0 + 0.6 * hits)
            if hours <= 2.0 and abs(it.get("score", 0.0)) > 0:
                breaking += 1
        else:
            w *= 0.2
        num += w * it["score"]
        den += w
        if it["score"] > 0:
            up += 1
        elif it["score"] < 0:
            down += 1
    raw = num / den if den else 0.0
    newest_h = round(max((now - latest).total_seconds() / 3600.0, 0.0), 2) if latest else None
    return {
        "score": round(max(-1.0, min(1.0, raw)), 3),
        "n": len(items),
        "up": up,
        "down": down,
        "energy": energy,
        "breaking": breaking,
        "latest_at": latest.isoformat() if latest else None,
        "newest_hours": newest_h,
    }


# ---------------------------------------------------------- alineación
def _series_map(payload: dict) -> dict[str, list[tuple[str, float]]]:
    out: dict[str, list[tuple[str, float]]] = {}
    for s in payload.get("series", []):
        pts = [(p["dia"], float(p["valor"])) for p in s.get("puntos", []) if p.get("valor")]
        if pts:
            out[s["code"]] = pts
    return out


def _ffill(dates: list[date], pairs: list[tuple[str, float]], fallback: float | None = None):
    import numpy as np

    m = {d: v for d, v in pairs}
    out, last = [], (fallback if fallback is not None else (pairs[0][1] if pairs else 0.0))
    for d in dates:
        key = d.isoformat()
        if key in m:
            last = m[key]
        out.append(last)
    return np.asarray(out, dtype=float)


def align(payload: dict, brent: list[tuple[str, float]], eur: list[tuple[str, float]]) -> dict:
    import numpy as np

    sm = _series_map(payload)
    all_dates = sorted({d for pts in sm.values() for d, _ in pts})
    dates = [date.fromisoformat(d) for d in all_dates]
    prices = {}
    for code in FUELS:
        pairs = sm.get(code)
        if not pairs:
            continue
        arr = _ffill(dates, pairs)
        prices[code] = arr
    brent_arr = _ffill(dates, brent)
    eur_arr = _ffill(dates, eur)
    return {"dates": dates, "prices": prices, "brent": brent_arr, "eurusd": eur_arr}
