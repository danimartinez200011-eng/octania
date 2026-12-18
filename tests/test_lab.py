"""Pruebas del laboratorio: columnas, referencias y elección de ganador."""
import unittest

from app import features
from experiments import lab


def fila(fuel="g95e5", h=7, s="S2", fam="delta", lam=1.0, mae=0.02,
         cov=89.5, dirn=70.0, blend=0.8):
    return {"fuel": fuel, "horizon": h, "set": s, "family": fam, "lam": lam,
            "blend": blend, "mae": mae, "mape": mae * 40, "direction": dirn,
            "coverage": cov, "skill": 5.0, "n": 700, "naive_mae": mae * 1.1,
            "drift_mae": mae * 1.2}


class TestColumnas(unittest.TestCase):
    def test_cada_conjunto_tiene_sus_columnas(self):
        cols = lab.column_sets()
        self.assertEqual(set(cols), {"S1", "S2", "S3", "S4", "S5"})
        for name, idx in cols.items():
            self.assertEqual(len(idx), len(features.SETS[name]))
            self.assertEqual(len(set(idx)), len(idx), f"{name} repite columnas")
            self.assertEqual([features.ALL_FEATURES[i] for i in idx], features.SETS[name])

    def test_orden_de_columnas_coherente(self):
        cols = lab.column_sets()
        self.assertEqual(cols["S1"], list(range(len(cols["S1"]))))


class TestSeleccion(unittest.TestCase):
    def test_gana_el_de_menor_error(self):
        rows = [fila(mae=0.03), fila(mae=0.01, s="S4"), fila(mae=0.02, fam="level")]
        best = lab.select_best(rows)
        self.assertEqual(best["g95e5"]["7"]["set"], "S4")
        self.assertEqual(best["g95e5"]["7"]["family"], "mezcla")
        self.assertEqual(best["g95e5"]["7"]["stack"][0]["family"], "delta")

    def test_descarta_banda_descalibrada(self):
        rows = [fila(mae=0.001, cov=70.0), fila(mae=0.02, cov=90.0)]
        best = lab.select_best(rows)
        self.assertEqual(best["g95e5"]["7"]["coverage"], 90.0)

    def test_varios_combustibles_y_plazos(self):
        rows = [fila(fuel="g95e5", h=1), fila(fuel="g95e5", h=14),
                fila(fuel="gasoleo-a", h=7)]
        best = lab.select_best(rows)
        self.assertEqual(set(best), {"g95e5", "gasoleo-a"})
        self.assertEqual(set(best["g95e5"]), {"1", "14"})
        self.assertEqual(set(best["gasoleo-a"]), {"7"})

    def test_todo_vacio(self):
        self.assertEqual(lab.select_best([]), {})


class TestReferencias(unittest.TestCase):
    def setUp(self):
        import numpy as np
        self.p = 1.5 + np.cumsum(np.full(700, 0.0002))

    def test_persistencia_tiene_error_bajo_en_tendencia_suave(self):
        m = lab.persistence_baseline(self.p, 14)
        self.assertLess(m["mae"], 0.01)

    def test_drift_es_finito(self):
        m = lab.drift_baseline(self.p, 7)
        self.assertTrue(0 <= m["coverage90"] <= 100)
        self.assertGreater(m["n"], 0)


if __name__ == "__main__":
    unittest.main()
