"""Precios oficiales de carburantes desde geoportalgasolineras.es (MITECO).

El servicio REST del Ministerio (energia.serviciosmin.gob.es) no es accesible
desde algunos servidores (por ejemplo, los ejecutores de GitHub Actions: la
conexión caduca). El Geoportal de Precios de Carburantes publica el mismo dato
oficial en dos sitios que sí responden:

- ``resources/files/preciosEESS_es.xls``: hoja con todas las estaciones y sus
  precios, regenerada cada hora.
- ``rest/busquedaEstaciones``: listado de estaciones con su identificador
  oficial (IDEESS) y coordenadas.

Este módulo junta ambos y devuelve un volcado con el mismo formato que la API
del Ministerio, para que el resto de la aplicación no necesite cambios.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import unicodedata
import urllib.request
from datetime import datetime
from io import BytesIO

from .config import CCAA, PROVINCES
from .sources import MINISTRY_KEYS

UA = {"User-Agent": "Oraculitro/1.0 (proyecto personal, datos publicos MITECO)"}
XLS_URL = "https://geoportalgasolineras.es/resources/files/preciosEESS_es.xls"
META_URL = "https://geoportalgasolineras.es/rest/busquedaEstaciones"

# Búsqueda sin filtros: todas las estaciones de España (solo metadatos).
FILTER = {
    "tipoEstacion": "EESS", "idProvincia": None, "idMunicipio": None,
    "idProducto": None, "rotulo": "", "eessEconomicas": False,
    "conPlanesDescuento": False, "horarioInicial": "", "horarioFinal": "",
    "calle": "", "numero": "", "codPostal": "", "tipoVenta": None,
    "tipoServicio": None, "idOperador": None, "nombrePlan": "",
    "idTipoDestinatario": None, "x0": -20, "y0": 27, "x1": 5, "y1": 44.5,
}

COLUMNS = {
    "provincia": "Provincia",
    "municipio": "Municipio",
    "localidad": "Localidad",
    "cp": "Código postal",
    "direccion": "Dirección",
    "lng": "Longitud",
    "lat": "Latitud",
    "rotulo": "Rótulo",
    "horario": "Horario",
    "g95e5": "Precio gasolina 95 E5",
    "g98e5": "Precio gasolina 98 E5",
    "gasoleo-a": "Precio gasóleo A",
    "gasoleo-premium": "Precio gasóleo Premium",
}


def _norm(text: str) -> str:
    raw = unicodedata.normalize("NFKD", str(text or ""))
    raw = "".join(c for c in raw if not unicodedata.combining(c))
    return "".join(c for c in raw.upper() if c.isalnum())


def _province_lookup() -> dict[str, str]:
    """Nombre de provincia del Geoportal -> slug de config.PROVINCES."""
    out: dict[str, str] = {}
    for slug, (name, _ine, _ccaa) in PROVINCES.items():
        out[_norm(name)] = slug
    # Nombres tal y como los escribe el Geoportal.
    aliases = {
        "CORUNAA": "coruna-a", "PALMASLAS": "palmas-las",
        "RIOJALA": "rioja-la", "BALEARSILLES": "balears-illes",
        "SANTACRUZDETENERIFE": "santa-cruz-de-tenerife",
        "CASTELLONCASTELLO": "castellon-castello",
        "VALENCIAVALENCIA": "valencia-valencia",
    }
    out.update(aliases)
    return out


def _num(value) -> float | None:
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text.replace(".", "").replace(",", "."))
    except ValueError:
        try:
            return float(text.replace(",", "."))
        except ValueError:
            return None


def _curl(args: list[str], timeout: int) -> bytes | None:
    """Ejecuta curl con IPv4. Devuelve None si curl no está instalado."""
    last_rc = None
    for attempt in range(3):
        try:
            proc = subprocess.run(
                ["curl", "-4", "-fsSL", "--max-time", str(max(1, int(timeout))),
                 "-A", UA["User-Agent"], *args],
                capture_output=True, timeout=timeout + 8,
            )
        except FileNotFoundError:
            return None
        except subprocess.TimeoutExpired as exc:
            last_rc = "tiempo agotado"
            if attempt < 2:
                import time
                time.sleep(2)
            continue
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout
        last_rc = proc.returncode
        if attempt < 2:
            import time
            time.sleep(2)
    raise RuntimeError(f"No se pudo descargar del Geoportal (curl: {last_rc})")


def _get(url: str, timeout: int = 120) -> bytes:
    out = _curl([url], timeout)
    if out is not None:
        return out
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _post(url: str, payload: dict, timeout: int = 120) -> bytes:
    body = json.dumps(payload)
    out = _curl([
        "-X", "POST", "-H", "Content-Type: application/json; charset=UTF-8",
        "-H", "Accept: application/json", "--data-binary", body, url,
    ], timeout)
    if out is not None:
        return out
    req = urllib.request.Request(
        url, data=body.encode("utf-8"), method="POST",
        headers={**UA, "Content-Type": "application/json; charset=UTF-8",
                 "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _meta_index(estaciones: list[dict]):
    by_key: dict[tuple, str] = {}
    by_coord: dict[tuple, list[str]] = {}
    for item in estaciones:
        st = item.get("estacion") or item
        try:
            lat = round(float(st["coordenadaY_dec"]), 4)
            lng = round(float(st["coordenadaX_dec"]), 4)
            sid = str(st["id"])
        except (KeyError, TypeError, ValueError):
            continue
        by_key[(lat, lng, _norm(st.get("rotulo", "")))] = sid
        by_coord.setdefault((lat, lng), []).append(sid)
    return by_key, by_coord


def fetch_dump() -> dict:
    """Descarga y mezcla la hoja oficial con los identificadores de estación."""
    import xlrd  # import local: solo hace falta al descargar

    xls = _get(XLS_URL, timeout=120)
    meta_raw = _post(META_URL, FILTER, timeout=120)
    meta = json.loads(meta_raw).get("estaciones") or []
    by_key, by_coord = _meta_index(meta)

    book = xlrd.open_workbook(file_contents=xls)
    sheet = book.sheet_by_index(0)
    header_row = None
    for r in range(min(8, sheet.nrows)):
        row = [str(sheet.cell_value(r, c)).strip() for c in range(sheet.ncols)]
        if COLUMNS["provincia"] in row and COLUMNS["lat"] in row:
            header_row = r
            header = row
            break
    if header_row is None:
        raise RuntimeError("La hoja del Geoportal no tiene las columnas esperadas.")
    col = {key: header.index(label) for key, label in COLUMNS.items() if label in header}
    missing = [k for k in COLUMNS if k not in col]
    if missing:
        raise RuntimeError(f"Faltan columnas en la hoja del Geoportal: {missing}")

    fecha_txt = str(sheet.cell_value(0, 1)).strip() if sheet.ncols > 1 else ""
    try:
        datetime.strptime(fecha_txt.split(" ")[0], "%d/%m/%Y")
        fecha = fecha_txt
    except Exception:
        fecha = datetime.now().strftime("%d/%m/%Y %H:%M")

    prov_lookup = _province_lookup()
    items: list[dict] = []
    used_ids: set[str] = set()
    for r in range(header_row + 1, sheet.nrows):
        row = [sheet.cell_value(r, c) for c in range(sheet.ncols)]
        lat = _num(row[col["lat"]])
        lng = _num(row[col["lng"]])
        rotulo = str(row[col["rotulo"]]).strip()
        provincia = str(row[col["provincia"]]).strip()
        slug = prov_lookup.get(_norm(provincia))
        if slug is None:
            continue
        _name, ine, ccaa_slug = PROVINCES[slug]
        ccaa_code = CCAA[ccaa_slug][1]
        prices = {}
        for fuel, label in MINISTRY_KEYS.items():
            v = _num(row[col[fuel]])
            if v and 0.3 < v < 4.0:
                prices[label] = f"{v:.3f}".replace(".", ",")
        if not prices:
            continue
        sid = None
        if lat is not None and lng is not None:
            sid = by_key.get((round(lat, 4), round(lng, 4), _norm(rotulo)))
            if sid is None or sid in used_ids:
                for cand_id in by_coord.get((round(lat, 4), round(lng, 4))) or []:
                    if cand_id not in used_ids:
                        sid = cand_id
                        break
        if sid is None or sid in used_ids:
            seed = f"{lat},{lng},{_norm(rotulo)},{_norm(provincia)},{r}"
            sid = "g" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:10]
        used_ids.add(sid)

        item = {
            "IDEESS": sid,
            "Rótulo": rotulo,
            "Dirección": str(row[col["direccion"]]).strip(),
            "Municipio": str(row[col["localidad"]]).strip()
            or str(row[col["municipio"]]).strip(),
            "C.P.": str(row[col["cp"]]).strip(),
            "IDProvincia": ine,
            "IDCCAA": ccaa_code,
            "Horario": str(row[col["horario"]]).strip(),
            "Latitud": "" if lat is None else f"{lat:.6f}".replace(".", ","),
            "Longitud (WGS84)": "" if lng is None else f"{lng:.6f}".replace(".", ","),
        }
        item.update(prices)
        items.append(item)

    if len(items) < 100:
        raise RuntimeError("La hoja del Geoportal trae muy pocas estaciones.")
    return {"Fecha": fecha, "ListaEESSPrecio": items, "ResultadoConsulta": "OK"}
