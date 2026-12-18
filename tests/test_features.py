"""Pruebas de las variables: festivos, formas, valores y ausencia de fugas."""
import unittest
from datetime import date, timedelta

import numpy as np

from app import features


def synthetic(n=600, start=date(2024, 1, 1)):
    rng = np.random.default_rng(7)
    dates = [start + timedelta(days=i) for i in range(n)]
    p = 1.5 + np.cumsum(rng.normal(0, 0.004, n))
    b = 80 + np.cumsum(rng.normal(0, 0.3, n))
    e = 1.08 + np.cumsum(rng.normal(0, 0.0005, n))
    return p, b, e, dates


class TestFestivos(unittest.TestCase):
    def test_viernes_santo_2026(self):
        # Pascua 2026: 5 de abril. Viernes Santo: 3 de abril.
        self.assertEqual(features._easter(2026), date(2026, 4, 5))
        self.assertEqual(features.days_to_holiday(date(2026, 3, 31)), 3)

    def test_limite_y_orden(self):
        hs = features.holidays()
        self.assertEqual(hs, sorted(hs))
        self.assertTrue(all(2006 <= h.year <= 2030 for h in hs))
        self.assertEqual(features.days_to_holiday(date(2030, 12, 31)), 21)

    def test_navidad(self):
        self.assertEqual(features.days_to_holiday(date(2026, 12, 20)), 5)


class TestVariables(unittest.TestCase):
    def test_todas_las_variables_existen_y_son_finitas(self):
        p, b, e, dates = synthetic()
        ctx = features.context(p, b, e)
        for i in (400, 500, 599):
            row = features.values(p, b, e, dates, i, ctx)
            self.assertEqual(set(row), set(features.ALL_FEATURES))
            for k, v in row.items():
                self.assertTrue(np.isfinite(v), f"{k} no es finito en {i}")
                self.assertLess(abs(v), 1e6, f"{k} fuera de rango en {i}")

    def test_conjuntos_son_subconjuntos(self):
        s1 = set(features.SETS["S1"])
        s2 = set(features.SETS["S2"])
        s3 = set(features.SETS["S3"])
        s4 = set(features.SETS["S4"])
        s5 = set(features.SETS["S5"])
        self.assertTrue(s1 < s2 < s3 < s4 < s5)
        self.assertEqual(s5, set(features.ALL_FEATURES))
        self.assertIn("dias_sin_cambio", s5)

    def test_build_alinea_objetivo(self):
        p, b, e, dates = synthetic()
        for h in (1, 7, 14):
            X, y, idx, base = features.build(p, b, e, dates, h, features.ALL_FEATURES)
            self.assertEqual(X.shape, (len(idx), len(features.ALL_FEATURES)))
            self.assertEqual(len(y), len(idx))
            self.assertEqual(len(base), len(idx))
            np.testing.assert_allclose(y, p[idx + h], rtol=0, atol=1e-12)
            np.testing.assert_allclose(base, p[idx], rtol=0, atol=1e-12)
            self.assertLessEqual(idx.max(), len(p) - 1 - h)

    def test_sin_fugas_en_el_futuro(self):
        """Cambiar los últimos días no debe alterar las filas anteriores."""
        p, b, e, dates = synthetic()
        X1, _, idx1, _ = features.build(p, b, e, dates, 7, features.ALL_FEATURES)
        p2 = p.copy()
        p2[-3:] += 0.5
        X2, _, idx2, _ = features.build(p2, b, e, dates, 7, features.ALL_FEATURES)
        np.testing.assert_array_equal(idx1, idx2)
        keep = idx1 < len(p) - 10
        np.testing.assert_allclose(X1[keep], X2[keep], atol=1e-12)

    def test_row_now(self):
        p, b, e, dates = synthetic()
        row = features.row_now(p, b, e, dates, features.ALL_FEATURES)
        self.assertEqual(row.shape, (len(features.ALL_FEATURES),))
        self.assertEqual(row[features.ALL_FEATURES.index("p_now")], p[-1])

    def test_drivers_ordenados(self):
        names = ["a", "b", "c"]
        out = features.top_drivers(names, np.array([0.1, -3.0, 0.2]), 2)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["value"], -3.0)


if __name__ == "__main__":
    unittest.main()
