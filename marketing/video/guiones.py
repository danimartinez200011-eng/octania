"""Guiones y datos reales del lote 1 de CocheIA (26 de diciembre de 2026).

Datos verificados contra el JSON público de CocheIA (gasolina 95, 26-12-2026):
- Media nacional: 1,436 €/L · previsión a 14 días: 1,426 € · «se queda igual»
  · banda del 90 %: 1,329–1,504 € · acierto medido a 14 días: 71,4 %.
- Sevilla: PLENERGY, Calle Metalurgia, s/n: 1,189 €/L. REPSOL, Ronda de
  Capuchinos, 1: 1,611 €/L. A 3,26 km. Diferencia: 0,422 €/L (21,10 € por
  depósito de 50 L; 506,40 € al año con 2 depósitos al mes).
- Madrid (provincia): 858 gasolineras. BALLENOIL, Calle Constitución, 81
  (Fuenlabrada): 1,185 €/L. Mediana: 1,499 €/L. Diferencia: 0,314 €/L
  (15,70 € por depósito de 50 L; 376,80 € al año con 2 depósitos al mes).
"""

from __future__ import annotations


def ov(items, y, **kw):
    d = {"items": items, "y": y}
    d.update(kw)
    return d


def T(text, size, color="cream", font_="bold", **kw):
    d = {"text": text, "size": size, "color": color, "font": font_}
    d.update(kw)
    return d


V3 = {
    "slug": "duelo-sevilla",
    "titulo": "Duelo de proximidad: Sevilla (1,189 € vs 1,611 €)",
    "scenes": [
        {
            "kind": "shot", "img": "05-sevilla-lista.png", "z0": 1.30, "z1": 1.18,
            "f0": (0.50, 0.60), "f1": (0.52, 0.55), "min_dur": 2.3, "tail": 0.22,
            "meta": "26 dic 2026 · precio oficial",
            "overlays": [
                ov([T("1,189 €", 150, "dark", "black"), T("frente a 1,611 €", 62, "dark", "bold")],
                   240, bg="lime", w=900),
                ov([T("Misma ciudad. 3 km.", 50, "cream", "bold")], 560, bg="dark", w=900),
            ],
            "voice": [
                {"text": "Sevilla: 1,189 euros el litro. A tres kilometros, 1,611.",
                 "rate": "+28%", "pitch": "-3Hz", "gap": 0.10},
            ],
        },
        {
            "kind": "shot", "img": "05-sevilla-lista.png", "z0": 1.05, "z1": 1.15,
            "f0": (0.42, 0.56), "f1": (0.40, 0.50), "min_dur": 2.2, "tail": 0.22,
            "meta": "Sevilla · 26 dic 2026",
            "overlays": [
                ov([T("PLENERGY · Calle Metalurgia, s/n", 44, "cream", "bold"),
                    T("1,189 €/L", 96, "lime", "black")], 1160, bg="dark", w=940, line=0),
            ],
            "voice": [
                {"text": "En Calle Metalurgia, PLENERGY: 1,189.", "rate": "+26%", "gap": 0.10},
            ],
        },
        {
            "kind": "card", "bg": "lime", "min_dur": 2.2, "tail": 0.22, "meta": "Sevilla · 26 dic 2026",
            "overlays": [
                ov([T("Calle Metalurgia", 38, "cream", "bold"), T("PLENERGY  1,189 €", 74, "cream", "black")],
                   320, bg="dark", w=940, line=0),
                ov([T("Ronda de Capuchinos", 38, "cream", "bold"), T("REPSOL  1,611 €", 74, "cream", "black")],
                   700, bg="dark", w=940, line=0),
                ov([T("0,422 € de diferencia por litro", 58, "dark", "black")], 1120, bg="cream", w=940, line=1),
            ],
            "voice": [
                {"text": "En Ronda de Capuchinos, REPSOL: 1,611.", "rate": "+24%", "gap": 0.10},
                {"text": "Cuatrocientos veintidos milesimas.", "rate": "+14%", "pitch": "-4Hz", "gap": 0.10},
            ],
        },
        {
            "kind": "card", "bg": "dark", "min_dur": 2.2, "tail": 0.22, "meta": "Depósito de 50 litros",
            "overlays": [
                ov([T("Depósito de 50 L", 42, "lime", "bold"), T("21,10 €", 150, "cream", "black")],
                   320, bg="lime", w=940, line=0),
                ov([T("Dos depósitos al mes", 42, "lime", "bold"), T("506 € al año", 118, "cream", "black")],
                   880, bg="dark", w=940, line=1),
            ],
            "voice": [
                {"text": "Cincuenta litros: veintiun euros con diez.", "rate": "+26%", "gap": 0.12},
                {"text": "Dos al mes: quinientos seis al año.", "rate": "+22%", "pitch": "-4Hz", "gap": 0.10},
            ],
        },
        {
            "kind": "shot", "img": "06-sevilla-buscar.png", "z0": 1.12, "z1": 1.02,
            "f0": (0.5, 0.42), "f1": (0.5, 0.36), "min_dur": 2.2, "tail": 0.22,
            "meta": "Precio de hoy, no predicción",
            "overlays": [
                ov([T("Esto es precio oficial de hoy, 26 de diciembre.", 46, "cream", "bold"),
                    T("No es una predicción: es lo que marca el surtidor.", 38, "lime", "reg")],
                   1120, bg="dark", w=940, line=0),
            ],
            "voice": [
                {"text": "Precio oficial de hoy, veintiseis de diciembre. No es una prediccion.",
                 "rate": "+26%", "gap": 0.10},
            ],
        },
        {
            "kind": "shot", "img": "05-sevilla-lista.png", "z0": 1.18, "z1": 1.30,
            "f0": (0.52, 0.55), "f1": (0.50, 0.60), "min_dur": 2.4, "tail": 0.26,
            "meta": "octania-app.github.io/octania",
            "overlays": [
                ov([T("Mira la tuya en CocheIA", 68, "dark", "black"),
                    T("Gratis · sin registro · toda España", 40, "dark", "bold")],
                   1120, bg="lime", w=940, line=0),
                ov([T("Voz generada · datos reales de CocheIA", 28, "muted", "reg")], 1380, bg="dark", w=940, t=1.2),
            ],
            "voice": [
                {"text": "Míralo en CocheIA. Gratis. Búscalo en Google como CocheIA.",
                 "rate": "+26%", "gap": 0.08},
            ],
        },
    ],
}

V4 = {
    "slug": "llenar-hoy-o-esperar",
    "titulo": "Ventana temporal: hoy 1,436 € → 14 días 1,426 €",
    "scenes": [
        {
            "kind": "panel", "img": "02-precio.png", "top": 260, "bottom": 1120, "min_dur": 2.2, "tail": 0.22,
            "meta": "Gasolina 95 · media nacional",
            "overlays": [
                ov([T("Hoy 1,436 €", 84, "dark", "black"), T("En 2 semanas: 1,426 €", 54, "dark", "bold")],
                   1160, bg="lime", w=940, line=0),
            ],
            "voice": [
                {"text": "Hoy, 1,436. En dos semanas, la prevision es 1,426.", "rate": "+26%", "gap": 0.10},
            ],
        },
        {
            "kind": "panel", "img": "03-reco.png", "top": 480, "bottom": 1120, "min_dur": 2.2, "tail": 0.22,
            "meta": "26 dic 2026 · datos oficiales",
            "overlays": [
                ov([T("La app responde: se queda igual", 64, "dark", "black"),
                    T("0,010 €/L de cambio previsto en 14 días", 42, "dark", "bold")],
                   1170, bg="lime", w=940, line=0),
            ],
            "voice": [
                {"text": "La app lo dice claro: se queda igual.", "rate": "+26%", "gap": 0.10},
            ],
        },
        {
            "kind": "card", "bg": "dark", "min_dur": 2.2, "tail": 0.22, "meta": "Previsión con margen de error",
            "overlays": [
                ov([T("Banda del 90 %", 42, "lime", "bold"), T("1,329 – 1,504 €", 96, "cream", "black")],
                   330, bg="dark", w=940, line=0),
                ov([T("Acierto medido a 14 días", 42, "dark", "bold"), T("71,4 %", 132, "dark", "black")],
                   840, bg="lime", w=940, line=1),
            ],
            "voice": [
                {"text": "Banda del noventa por ciento: de 1,329 a 1,504.", "rate": "+24%", "gap": 0.10},
                {"text": "Acierto medido a dos semanas: setenta y uno coma cuatro por ciento.",
                 "rate": "+20%", "pitch": "-4Hz", "gap": 0.10},
            ],
        },
        {
            "kind": "card", "bg": "lime", "min_dur": 2.2, "tail": 0.22, "meta": "10.971 gasolineras · 26 dic 2026",
            "overlays": [
                ov([T("Es una estimación.", 82, "cream", "black"), T("No es una garantía.", 62, "lime", "bold")],
                   400, bg="dark", w=940, line=0),
                ov([T("Media de 10.971 gasolineras", 40, "dark", "bold"),
                    T("Datos oficiales del 26 de diciembre", 40, "dark", "bold")],
                   900, bg="cream", w=940, t=0.0),
            ],
            "voice": [
                {"text": "Es una estimacion con margen de error. No es una garantia.",
                 "rate": "+14%", "pitch": "-4Hz", "gap": 0.10},
            ],
        },
        {
            "kind": "panel", "img": "02-precio.png", "top": 260, "bottom": 1120, "min_dur": 2.3, "tail": 0.26,
            "meta": "octania-app.github.io/octania",
            "overlays": [
                ov([T("Antes de repostar, míralo en CocheIA", 58, "dark", "black"),
                    T("Búscalo en Google como CocheIA · gratis", 40, "dark", "bold")],
                   1160, bg="lime", w=940, line=0),
                ov([T("Voz generada · datos reales de CocheIA", 28, "muted", "reg")], 1400, bg="dark", w=940, t=1.2),
            ],
            "voice": [
                {"text": "Míralo en CocheIA. Búscalo en Google como CocheIA.", "rate": "+26%", "gap": 0.08},
            ],
        },
    ],
}

V5 = {
    "slug": "madrid-376-euros",
    "titulo": "Radar de provincia + calculadora: Madrid, 376,80 € al año",
    "scenes": [
        {
            "kind": "shot", "img": "08b-madrid-tabla.png", "z0": 1.26, "z1": 1.14,
            "f0": (0.45, 0.36), "f1": (0.50, 0.30), "min_dur": 2.3, "tail": 0.22,
            "meta": "26 dic 2026 · precio oficial",
            "overlays": [
                ov([T("Madrid: 1,185 €", 104, "dark", "black"), T("mediana 1,499 €", 54, "dark", "bold")],
                   240, bg="lime", w=900),
                ov([T("858 gasolineras en la provincia", 46, "cream", "bold")], 610, bg="dark", w=900),
            ],
            "voice": [
                {"text": "En Madrid, la mas barata: 1,185 euros el litro. La mediana, 1,499.",
                 "rate": "+26%", "pitch": "-3Hz", "gap": 0.10},
            ],
        },
        {
            "kind": "shot", "img": "08b-madrid-tabla.png", "z0": 1.02, "z1": 1.12,
            "f0": (0.45, 0.50), "f1": (0.42, 0.42), "min_dur": 2.2, "tail": 0.22,
            "meta": "Madrid · 26 dic 2026",
            "overlays": [
                ov([T("BALLENOIL · 1,185 €/L", 58, "lime", "black"),
                    T("Mediana de Madrid: 1,499 €/L", 44, "cream", "bold"),
                    T("0,314 € por litro de diferencia", 44, "orange", "bold")],
                   1120, bg="dark", w=940, line=0),
            ],
            "voice": [
                {"text": "La mediana, 1,499. Trescientos catorce milesimas por litro.",
                 "rate": "+22%", "gap": 0.10},
            ],
        },
        {
            "kind": "card", "bg": "dark", "min_dur": 2.2, "tail": 0.22, "meta": "Depósito de 50 litros",
            "overlays": [
                ov([T("Depósito de 50 L", 42, "lime", "bold"), T("15,70 €", 150, "cream", "black")],
                   320, bg="lime", w=940, line=0),
                ov([T("Dos depósitos al mes", 42, "lime", "bold"), T("376,80 € al año", 110, "cream", "black")],
                   880, bg="dark", w=940, line=1),
            ],
            "voice": [
                {"text": "Cincuenta litros: quince euros con setenta.", "rate": "+26%", "gap": 0.12},
                {"text": "Dos al mes: trescientos setenta y seis con ochenta al año.",
                 "rate": "+20%", "pitch": "-4Hz", "gap": 0.10},
            ],
        },
        {
            "kind": "shot", "img": "08-madrid.png", "z0": 1.10, "z1": 1.24,
            "f0": (0.5, 0.55), "f1": (0.5, 0.60), "min_dur": 2.2, "tail": 0.22,
            "meta": "858 gasolineras · 26 dic 2026",
            "overlays": [
                ov([T("Cada punto del mapa, una gasolinera", 48, "cream", "bold"),
                    T("Verde: más barata · Rojo: más cara", 38, "lime", "reg")],
                   1120, bg="dark", w=940, line=0),
            ],
            "voice": [
                {"text": "Y en el mapa ves cada gasolinera de tu zona, de la mas barata a la mas cara.",
                 "rate": "+20%", "gap": 0.10},
            ],
        },
        {
            "kind": "shot", "img": "08b-madrid-tabla.png", "z0": 1.14, "z1": 1.26,
            "f0": (0.50, 0.30), "f1": (0.45, 0.36), "min_dur": 2.4, "tail": 0.26,
            "meta": "octania-app.github.io/octania",
            "overlays": [
                ov([T("Mira la tuya en CocheIA", 68, "dark", "black"),
                    T("Gratis · sin registro · toda España", 40, "dark", "bold")],
                   1120, bg="lime", w=940, line=0),
                ov([T("Voz generada · datos reales de CocheIA", 28, "muted", "reg")], 1380, bg="dark", w=940, t=1.2),
            ],
            "voice": [
                {"text": "Míralo en CocheIA. Búscalo en Google como CocheIA.", "rate": "+26%", "gap": 0.08},
            ],
        },
    ],
}

VIDS = {"v3": V3, "v4": V4, "v5": V5}
