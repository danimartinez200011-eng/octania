"""Configuración central del proyecto Oraculitro."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DB_PATH = DATA / "octania.sqlite"
STATIC = Path(__file__).resolve().parent / "static"

DATA.mkdir(parents=True, exist_ok=True)

HORIZONS = (1, 2, 3, 7, 14)

FUELS = {
    "g95e5": "Gasolina 95",
    "gasoleo-a": "Diésel A",
    "g98e5": "Gasolina 98",
    "gasoleo-premium": "Diésel Premium",
}

# Ventana de evaluación (días hacia atrás sobre los que se mide el acierto).
EVAL_DAYS = 730
# Cambio mínimo (€/l) para llamar "sube" o "baja". Por debajo de esto, "igual".
DEAD_ZONE = {1: 0.001, 2: 0.001, 3: 0.002, 7: 0.003, 14: 0.004}
# El modelo se moja solo en los días más claros: esta es la cuota de días que cubre.
SELECTIVE_COVERAGE = 0.6
# A partir de qué corte se considera que el modelo se moja (se recalcula en cada medida).
SELECTIVE_MIN = 0.002
# Listón de acierto que busca el corte de dirección, y días mínimos que debe cubrir.
GATE_TARGET = 0.84
GATE_MIN_COVERAGE = 0.15
# Cada cuántos días se reajusta el modelo en la validación caminante.
REFIT_EVERY = 28
# Valores de regularización que el modelo prueba y elige solo.
LAMBDAS = (1.0, 10.0, 60.0)
# Horizonte con el que se aprende la señal de noticias (días).
NEWS_MIN_SAMPLES = 30

# Comunidades autónomas: slug de la API -> (nombre, código del Ministerio).
# El código es el IDCCAA que trae el volcado oficial de estaciones.
CCAA = {
    "andalucia": ("Andalucía", "01"),
    "aragon": ("Aragón", "02"),
    "principado-de-asturias": ("Asturias", "03"),
    "illes-balears": ("Illes Balears", "04"),
    "canarias": ("Canarias", "05"),
    "cantabria": ("Cantabria", "06"),
    "castilla-la-mancha": ("Castilla-La Mancha", "07"),
    "castilla-y-leon": ("Castilla y León", "08"),
    "cataluna": ("Cataluña", "09"),
    "comunitat-valenciana": ("Comunitat Valenciana", "10"),
    "extremadura": ("Extremadura", "11"),
    "galicia": ("Galicia", "12"),
    "comunidad-de-madrid": ("Comunidad de Madrid", "13"),
    "region-de-murcia": ("Región de Murcia", "14"),
    "comunidad-foral-de-navarra": ("Navarra", "15"),
    "pais-vasco": ("País Vasco", "16"),
    "la-rioja": ("La Rioja", "17"),
    "ceuta": ("Ceuta", "18"),
    "melilla": ("Melilla", "19"),
}

# Las 52 provincias: slug de la API -> (nombre, código INE, comunidad).
PROVINCES = {
    "araba-alava": ("Araba/Álava", "01", "pais-vasco"),
    "albacete": ("Albacete", "02", "castilla-la-mancha"),
    "alicante": ("Alicante", "03", "comunitat-valenciana"),
    "almeria": ("Almería", "04", "andalucia"),
    "avila": ("Ávila", "05", "castilla-y-leon"),
    "badajoz": ("Badajoz", "06", "extremadura"),
    "balears-illes": ("Illes Balears", "07", "illes-balears"),
    "barcelona": ("Barcelona", "08", "cataluna"),
    "burgos": ("Burgos", "09", "castilla-y-leon"),
    "caceres": ("Cáceres", "10", "extremadura"),
    "cadiz": ("Cádiz", "11", "andalucia"),
    "castellon-castello": ("Castellón", "12", "comunitat-valenciana"),
    "ciudad-real": ("Ciudad Real", "13", "castilla-la-mancha"),
    "cordoba": ("Córdoba", "14", "andalucia"),
    "coruna-a": ("A Coruña", "15", "galicia"),
    "cuenca": ("Cuenca", "16", "castilla-la-mancha"),
    "girona": ("Girona", "17", "cataluna"),
    "granada": ("Granada", "18", "andalucia"),
    "guadalajara": ("Guadalajara", "19", "castilla-la-mancha"),
    "gipuzkoa": ("Gipuzkoa", "20", "pais-vasco"),
    "huelva": ("Huelva", "21", "andalucia"),
    "huesca": ("Huesca", "22", "aragon"),
    "jaen": ("Jaén", "23", "andalucia"),
    "leon": ("León", "24", "castilla-y-leon"),
    "lleida": ("Lleida", "25", "cataluna"),
    "rioja-la": ("La Rioja", "26", "la-rioja"),
    "lugo": ("Lugo", "27", "galicia"),
    "madrid": ("Madrid", "28", "comunidad-de-madrid"),
    "malaga": ("Málaga", "29", "andalucia"),
    "murcia": ("Murcia", "30", "region-de-murcia"),
    "navarra": ("Navarra", "31", "comunidad-foral-de-navarra"),
    "ourense": ("Ourense", "32", "galicia"),
    "asturias": ("Asturias", "33", "principado-de-asturias"),
    "palencia": ("Palencia", "34", "castilla-y-leon"),
    "palmas-las": ("Las Palmas", "35", "canarias"),
    "pontevedra": ("Pontevedra", "36", "galicia"),
    "salamanca": ("Salamanca", "37", "castilla-y-leon"),
    "santa-cruz-de-tenerife": ("S.C. de Tenerife", "38", "canarias"),
    "cantabria": ("Cantabria", "39", "cantabria"),
    "segovia": ("Segovia", "40", "castilla-y-leon"),
    "sevilla": ("Sevilla", "41", "andalucia"),
    "soria": ("Soria", "42", "castilla-y-leon"),
    "tarragona": ("Tarragona", "43", "cataluna"),
    "teruel": ("Teruel", "44", "aragon"),
    "toledo": ("Toledo", "45", "castilla-la-mancha"),
    "valencia-valencia": ("Valencia", "46", "comunitat-valenciana"),
    "valladolid": ("Valladolid", "47", "castilla-y-leon"),
    "bizkaia": ("Bizkaia", "48", "pais-vasco"),
    "zamora": ("Zamora", "49", "castilla-y-leon"),
    "zaragoza": ("Zaragoza", "50", "aragon"),
    "ceuta": ("Ceuta", "51", "ceuta"),
    "melilla": ("Melilla", "52", "melilla"),
}


def ccaa_of(provincia: str) -> str | None:
    """Comunidad a la que pertenece una provincia."""
    row = PROVINCES.get(provincia)
    return row[2] if row else None


def ine_of(provincia: str) -> str | None:
    """Código INE de una provincia."""
    row = PROVINCES.get(provincia)
    return row[1] if row else None


CACHE_HOURS = 6
NEWS_MAX_AGE_H = 10 / 60  # 10 minutos: la prensa se refresca sola
# La prensa mueve la previsión desde el primer día: este es el peso inicial
# (euros por litro por unidad de señal). Luego se aprende de las predicciones.
NEWS_PRIOR = 0.02
NEWS_MAX_ITEMS = 60
