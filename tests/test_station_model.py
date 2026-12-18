"""Pruebas del modelo por gasolinera: marcas, vecinos, matriz y fugas."""
import unittest
from datetime import date, timedelta

import numpy as np

from app import brands, station_model as sm


def _history(prices_a, prices_b=None, n=None):
    n = n or len(prices_a)
    start = date(2026, 1, 1)
    out = {}
    for k in range(n):
        day = (start + timedelta(days=k)).isoformat()
        out[day] = {
            "A": {"prov": "28", "ccaa": "13", "rotulo": "REPSOL S.A.",
                  "p": {"g95e5": prices_a[k]}},
            "B": {"prov": "28", "ccaa": "13", "rotulo": "BALLENOIL",
                  "p": {"g95e5": (prices_b or prices_a)[k]}},
        }
    return out


class TestMarcas(unittest.TestCase):
    def test_rotulos_sucios(self):
        self.assertEqual(brands.normalize("REPSOL S.A.")[0], "Repsol")
        self.assertEqual(brands.normalize("E.S. REPSOL")[0], "Repsol")
        self.assertEqual(brands.normalize("E.E.S.S. CARREFOUR")[2], "hipermercado")
        self.assertEqual(brands.normalize("PLENOIL S.L.")[2], "low_cost")
        self.assertEqual(brands.normalize("BALLENOIL")[0], "Ballenoil")
        self.assertEqual(brands.normalize("SIN MARCA")[2], "independiente")
        self.assertEqual(brands.normalize("CEPSA")[1], brands.normalize("MOEVE")[1])


class TestVecinos(unittest.TestCase):
    def test_no_se_incluye_y_respeta_radio(self):
        coords = {
            "A": (40.4168, -3.7038),
            "B": (40.4260, -3.7038),   # ~1 km
            "C": (41.3874, 2.1686),    # Barcelona, lejos
        }
        nb = sm.build_neighbors(coords, radius_km=5.0, k=8)
        self.assertIn("B", nb["A"])
        self.assertNotIn("A", nb["A"])
        self.assertNotIn("C", nb["A"])
        self.assertEqual(nb["C"], [])
        d = sm._haversine_km(*coords["A"], *coords["B"])
        self.assertTrue(0.5 < d < 1.5)

    def test_distancia_conocida(self):
        # Madrid - Barcelona: unos 505 km en línea recta.
        d = sm._haversine_km(40.4168, -3.7038, 41.3874, 2.1686)
        self.assertTrue(500 < d < 510)


class TestMatrizYSinFugas(unittest.TestCase):
    def setUp(self):
        base = [1.50 + 0.001 * (k % 5) + 0.0005 * k for k in range(24)]
        self.pa = base
        self.pb = [v + 0.03 for v in base]
        self.coords = {"A": (40.4168, -3.7038), "B": (40.4260, -3.7038)}

    def test_matriz_igual_a_features(self):
        tab = sm.Table(_history(self.pa, self.pb), "g95e5", coords=self.coords)
        f = tab.features("A", 12)
        self.assertIsNotNone(f)
        for k, v in f.items():
            self.assertTrue(np.isfinite(v), k)
        M = tab.matrix()
        row = M[tab.sindex["A"], 12]
        for k, name in enumerate(sm.FEATURES):
            self.assertAlmostEqual(float(row[k]), f[name], places=4)

    def test_cambiar_el_futuro_no_cambia_el_pasado(self):
        h1 = _history(self.pa, self.pb)
        pa2 = list(self.pa)
        pa2[18:] = [v + 0.5 for v in pa2[18:]]
        h2 = _history(pa2, self.pb)
        t1 = sm.Table(h1, "g95e5", coords=self.coords)
        t2 = sm.Table(h2, "g95e5", coords=self.coords)
        f1 = t1.features("A", 12)
        f2 = t2.features("A", 12)
        self.assertIsNotNone(f1)
        self.assertEqual(f1, f2)

    def test_sin_cambio_y_rachas(self):
        prices = [1.50] * 10 + [1.51] * 14
        tab = sm.Table(_history(prices, prices), "g95e5", coords=self.coords)
        f = tab.features("A", 13)
        self.assertEqual(f["sin_cambio"], 3.0)  # cambió en el día 10; 11,12,13 sin cambio
        self.assertAlmostEqual(f["ultimo_cambio"], 0.01, places=6)


if __name__ == "__main__":
    unittest.main()
