"""Normalización de rótulos de gasolineras.

El Ministerio publica el rótulo tal cual lo envía cada estación: REPSOL, REPSOL
S.A., E.S. REPSOL, CARREFOUR, E.E.S.S. CARREFOUR... Aquí se agrupan en una marca
limpia y un segmento comercial. Sin esto, el modelo trata como marcas distintas
cosas que son la misma.
"""
from __future__ import annotations

import re
import unicodedata

# (alias normalizado, marca limpia, grupo, segmento)
# El orden importa: lo más específico va primero.
ALIASES: list[tuple[str, str, str, str]] = [
    ("ballenoil", "Ballenoil", "Ballenoil", "low_cost"),
    ("plenoil", "Plenoil", "Plenoil", "low_cost"),
    ("petroprix", "Petroprix", "Petroprix", "low_cost"),
    ("plenergy", "Plenergy", "Plenergy", "low_cost"),
    ("easygas", "EasyGas", "EasyGas", "low_cost"),
    ("autonetoil", "Autonetoil", "Autonetoil", "low_cost"),
    ("gasexpress", "GasExpress", "GasExpress", "low_cost"),
    ("petrobox", "Petrobox", "Petrobox", "low_cost"),
    ("low cost", "Low cost", "Independiente", "low_cost"),
    ("bonarea", "BonÀrea", "BonÀrea", "hipermercado"),
    ("carrefour", "Carrefour", "Carrefour", "hipermercado"),
    ("alcampo", "Alcampo", "Alcampo", "hipermercado"),
    ("eroski", "Eroski", "Eroski", "hipermercado"),
    ("mercadona", "Mercadona", "Mercadona", "hipermercado"),
    ("lidl", "Lidl", "Lidl", "hipermercado"),
    ("aldi", "Aldi", "Aldi", "hipermercado"),
    ("costco", "Costco", "Costco", "hipermercado"),
    ("repsol", "Repsol", "Repsol", "abanderada"),
    ("cepsa", "Cepsa", "Cepsa/Moeve", "abanderada"),
    ("moeve", "Moeve", "Cepsa/Moeve", "abanderada"),
    ("galp", "Galp", "Galp", "abanderada"),
    ("shell", "Shell", "Shell", "abanderada"),
    ("bp", "BP", "BP", "abanderada"),
    ("disa", "Disa", "Disa", "abanderada"),
    ("campsa", "Campsa", "Repsol", "abanderada"),
    ("petronor", "Petronor", "Repsol", "abanderada"),
    ("eni", "Eni", "Eni", "abanderada"),
    ("avia", "Avia", "Avia", "abanderada"),
    ("q8", "Q8", "Q8", "abanderada"),
    ("tamoil", "Tamoil", "Tamoil", "abanderada"),
    ("cooperativa", "Cooperativa", "Cooperativa", "cooperativa"),
    ("cooperativa agraria", "Cooperativa", "Cooperativa", "cooperativa"),
    ("coop", "Cooperativa", "Cooperativa", "cooperativa"),
    ("agraria", "Cooperativa", "Cooperativa", "cooperativa"),
    ("sat ", "Cooperativa", "Cooperativa", "cooperativa"),
]

SEGMENTS = ("abanderada", "low_cost", "hipermercado", "cooperativa", "independiente")


def clean(text: str) -> str:
    """Mayúsculas, sin tildes y sin signos raros, con espacios simples."""
    low = unicodedata.normalize("NFKD", (text or "").lower())
    low = "".join(ch for ch in low if not unicodedata.combining(ch))
    low = re.sub(r"[^a-z0-9ñ ]+", " ", low)
    return re.sub(r"\s+", " ", low).strip()


def normalize(rotulo: str) -> tuple[str, str, str]:
    """Devuelve (marca, grupo, segmento) a partir del rótulo oficial."""
    t = clean(rotulo)
    for alias, brand, group, segment in ALIASES:
        a = clean(alias)
        if not a:
            continue
        if " " in a or len(a) <= 2:
            if re.search(r"(?:^| )" + re.escape(a) + r"(?: |$)", t):
                return brand, group, segment
        elif a in t:
            return brand, group, segment
    return "Independiente", "Independiente", "independiente"
