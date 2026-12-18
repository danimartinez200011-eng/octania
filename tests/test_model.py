"""Pruebas del modelo: ajuste, familias, validación caminante y métricas."""
import unittest

import numpy as np

from app import model


class TestRidge(unittest.TestCase):
    def test_recupera_una_recta(self):
        rng = np.random.default_rng(1)
        X = rng.normal(size=(500, 2))
        w = np.array([2.0, -3.0])
        y = 1.5 + X @ w
        m = model.Ridge(1e-6).fit(X, y)
        self.assertLess(float(np.max(np.abs(m.predict(X) - y))), 1e-3)

    def test_dos_formas_iguales(self):
        X = np.array([[0.0], [1.0], [2.0]])
        y = np.array([1.0, 3.0, 5.0])
        a = model.Ridge(1e-9).fit(X, y)
        b = model.Ridge(1e-9).fit(X, y)
        np.testing.assert_allclose(a.predict(X), b.predict(X))

    def test_una_sola_fila(self):
        X = np.array([[0.0, 1.0], [1.0, 0.0]])
        y = np.array([1.0, 2.0])
        m = model.Ridge(1.0).fit(X, y)
        self.assertEqual(m.predict(np.array([0.5, 0.5])).shape, (1,))


class TestFitter(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(3)
        self.X = rng.normal(size=(300, 4))
        self.base = 1.5 + rng.normal(0, 0.01, 300)
        self.y = self.base + 0.1 * self.X[:, 0] + rng.normal(0, 0.005, 300)

    def test_familias_predicen_formas(self):
        for fam in ("level", "delta", "ens"):
            f = model.Fitter(fam, 1.0, 0.4).fit(self.X, self.y, self.base)
            out = f.predict(self.X[:5], self.base[:5])
            self.assertEqual(out.shape, (5,))
            self.assertTrue(np.all(np.isfinite(out)))

    def test_delta_aprende_el_cambio(self):
        f = model.Fitter("delta", 1e-3).fit(self.X, self.y, self.base)
        pred = f.predict(self.X, self.base)
        self.assertLess(float(np.mean(np.abs(pred - self.y))), 0.02)

    def test_contribuciones_una_fila(self):
        f = model.Fitter("level", 1.0).fit(self.X, self.y, self.base)
        c = f.contributions(self.X[0])
        self.assertEqual(c.shape, (4,))


class TestHuber(unittest.TestCase):
    def test_resiste_un_dato_disparatado(self):
        rng = np.random.default_rng(11)
        X = rng.normal(size=(400, 2))
        y = 1.0 + 0.2 * X[:, 0]
        y[0] = 50.0  # un día roto
        limpio = model.Ridge(1e-6).fit(X, y)
        roble = model.HuberRidge(1e-6).fit(X, y)
        self.assertLess(float(np.max(np.abs(roble.predict(X) - (1.0 + 0.2 * X[:, 0])))),
                        float(np.max(np.abs(limpio.predict(X) - (1.0 + 0.2 * X[:, 0])))))

    def test_familia_hub(self):
        X = np.random.default_rng(2).normal(size=(200, 3))
        base = np.full(200, 1.5)
        y = base + 0.05 * X[:, 0]
        f = model.Fitter("hub", 1.0).fit(X, y, base)
        out = f.predict(X[:3], base[:3])
        self.assertEqual(out.shape, (3,))
        self.assertTrue(np.all(np.isfinite(out)))


class TestMezclaDeModelos(unittest.TestCase):
    def test_pesos_suman_uno(self):
        for k in (1, 2, 3):
            for w in model._simplex(k, 0.2):
                self.assertEqual(len(w), k)
                self.assertAlmostEqual(sum(w), 1.0, places=6)

    def test_elige_el_modelo_bueno(self):
        actual = np.array([1.1, 1.2, 1.3, 1.4])
        bueno = actual.copy()
        malo = actual + 0.5
        base = np.full(4, 1.0)
        pesos, mezcla = model.stack_best({"bueno": bueno, "malo": malo}, actual, base)
        self.assertEqual(pesos, {"bueno": 1.0})
        np.testing.assert_allclose(mezcla, actual)

    def test_reparte_pesos_si_los_dos_ayudan(self):
        rng = np.random.default_rng(4)
        actual = 1.5 + rng.normal(0, 0.01, 300)
        a = actual + rng.normal(0, 0.01, 300)
        b = actual + rng.normal(0, 0.01, 300)
        pesos, mezcla = model.stack_best({"a": a, "b": b}, actual, np.full(300, 1.5))
        self.assertEqual(len(pesos), 2)
        self.assertAlmostEqual(sum(pesos.values()), 1.0, places=2)
        self.assertLess(float(np.mean(np.abs(mezcla - actual))), 0.02)


class TestWalkForward(unittest.TestCase):
    def test_sin_futuro_y_sin_huecos(self):
        rng = np.random.default_rng(5)
        n = 900
        X = rng.normal(size=(n, 3))
        base = 1.4 + rng.normal(0, 0.01, n)
        y = base + 0.2 * X[:, 0]
        idx = np.arange(400, 400 + n)
        pred, actual, pos, bases = model.walk_forward(
            {"family": "delta", "lam": 1.0}, X, y, idx, base, eval_days=200)
        self.assertGreater(len(pred), 0)
        self.assertTrue(np.all(np.isfinite(pred)))
        self.assertTrue(np.all(pos <= idx.max()))

    def test_deriva_entra_en_la_mezcla(self):
        rng = np.random.default_rng(7)
        n = 500
        X = rng.normal(size=(n, 2))
        base = np.full(n, 1.5)
        y = base + 0.001 * X[:, 0]
        idx = np.arange(400, 400 + n)
        deriva = np.full(n, 0.01)
        preds, actual, _ = model.walk_forward_multi(
            {"m0": {"family": "delta"}, "m1": {"family": "deriva"}},
            X, y, idx, base, eval_days=100, refit=28, extra={"m1": deriva})
        self.assertEqual(len(preds["m1"]), len(actual))
        np.testing.assert_allclose(preds["m1"], base[-len(actual):] + 0.01)

    def test_historico_insuficiente(self):
        pred, *_ = model.walk_forward({"family": "delta", "lam": 1.0},
                                      np.zeros((10, 1)), np.zeros(10),
                                      np.arange(10), np.zeros(10))
        self.assertEqual(len(pred), 0)


class TestMezclaYmetricas(unittest.TestCase):
    def test_mezcla_descarta_modelo_malo(self):
        actual = np.array([1.0, 1.1, 1.2, 1.3])
        base = np.array([1.0, 1.0, 1.2, 1.3])
        malo = np.full(4, 9.0)
        w, blended = model.blend_best(malo, actual, base)
        self.assertEqual(w, 0.0)
        np.testing.assert_allclose(blended, base)

    def test_mezcla_usa_modelo_bueno(self):
        actual = np.array([1.1, 1.2, 1.3, 1.4])
        base = np.array([1.0, 1.0, 1.0, 1.0])
        w, _ = model.blend_best(actual, actual, base)
        self.assertEqual(w, 1.0)

    def test_metricas_conocidas(self):
        pred = np.array([1.0, 2.0, 3.0])
        actual = np.array([1.1, 1.9, 3.0])
        base = np.array([1.0, 2.0, 3.0])
        m = model.metrics(pred, actual, base)
        self.assertAlmostEqual(m["mae"], 0.0667, places=3)
        self.assertAlmostEqual(m["mape"], 4.785, places=2)
        self.assertEqual(m["n"], 3)
        self.assertTrue(0 <= m["coverage90"] <= 100)

    def test_metricas_vacias(self):
        self.assertEqual(model.metrics(np.array([]), np.array([]), np.array([])), {})

    def test_tres_respuestas(self):
        cambio = np.array([0.0, 0.0005, 0.02, -0.02, -0.0001])
        np.testing.assert_array_equal(model.three_way(cambio, 0.001),
                                      np.array([0, 0, 1, -1, 0]))

    def test_metricas_cuentan_el_igual(self):
        base = np.full(4, 1.5)
        actual = np.array([1.5, 1.5, 1.53, 1.47])
        pred = np.array([1.5, 1.5, 1.53, 1.47])
        m = model.metrics(pred, actual, base, dead=0.001)
        self.assertEqual(m["direction3"], 100.0)
        self.assertEqual(m["flat_rate"], 50.0)

    def test_acierto_selectivo_coge_los_mas_claros(self):
        base = np.full(5, 1.5)
        actual = np.array([1.56, 1.44, 1.52, 1.48, 1.57])
        pred = np.array([1.55, 1.45, 1.51, 1.49, 1.56])
        sel = model.selective_accuracy(pred, actual, base, coverage=0.4)
        self.assertEqual(sel["n"], 2)
        self.assertEqual(sel["accuracy"], 100.0)
        self.assertGreater(sel["cut"], 0.0)


if __name__ == "__main__":
    unittest.main()
