"""Pruebas del modelo de árboles: sin fuga de futuro, ancla y probabilidades."""
import unittest
from pathlib import Path

import numpy as np

from app import station_gbm, zone_anchor
from app.config import DATA
from app.station_features import StationFeatures, load_cache

CACHE = DATA / "station_cache.npz"


class TestStationFeatures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CACHE.exists():
            raise unittest.SkipTest("falta data/station_cache.npz")
        P, dates, sids, meta, coords = load_cache(CACHE, "g95e5")
        n = len(sids)
        pick = np.arange(0, n, max(1, n // 450))[:450]
        t0 = max(0, len(dates) - 160)
        cls.P = P[pick, t0:].copy()
        cls.dates = dates[t0:]
        cls.sids = [sids[j] for j in pick]
        cls.meta = {k: (meta[k][pick] if k != "brands" else meta[k]) for k in meta}
        cls.coords = {s: coords[s] for s in cls.sids if s in coords}
        cls.anchors = {h: {d: (0.0004 * h if k % 2 else -0.0003 * h)
                           for k, d in enumerate(cls.dates)}
                       for h in (1, 2, 3, 7, 14)}
        cls.latest = {h: -0.001 * h for h in (1, 2, 3, 7, 14)}

    def _sf(self, P):
        return StationFeatures(
            P, self.dates, self.sids, self.meta["prov"], self.meta["ccaa"],
            self.meta["brand"], self.meta["segment"], self.coords,
            anchors=self.anchors, anchor_latest=self.latest)

    def test_no_usa_dias_futuros(self):
        """Cambiar días posteriores al origen no puede cambiar sus variables."""
        i = len(self.dates) - 20
        base = self._sf(self.P).matrix_at(i, 7)
        P2 = self.P.copy()
        P2[:, i + 1:] = P2[:, i + 1:] * 1.08 + 0.03
        changed = self._sf(P2).matrix_at(i, 7)
        np.testing.assert_allclose(base, changed, rtol=0, atol=1e-6, equal_nan=True)

    def test_ancla_solo_usa_ultimo_dia(self):
        sf = self._sf(self.P)
        last = len(self.dates) - 1
        self.assertAlmostEqual(sf.anchor_at(7, last), self.latest[7], places=7)
        self.assertAlmostEqual(sf.anchor_at(7, last - 5), self.anchors[7][self.dates[last - 5]], places=7)

    def test_variables_finitas(self):
        X = self._sf(self.P).matrix_at(len(self.dates) - 1, 1)
        self.assertTrue(np.isfinite(X).all(), "hay variables con NaN o infinito")


class TestZoneAnchor(unittest.TestCase):
    def test_historia_y_ultimo(self):
        for fuel in ("g95e5", "gasoleo-a"):
            self.assertTrue(np.isfinite(zone_anchor.latest_for(fuel, 7)))
            hist = zone_anchor.history_for(fuel, 1)
            self.assertGreater(len(hist), 300)
            for v in list(hist.values())[-20:]:
                self.assertTrue(np.isfinite(v))
        data = zone_anchor.load_file()
        m = data["fuels"]["g95e5"]["1"]["metrics"]
        self.assertGreater(m["hit2"], 80)
        self.assertLess(m["mae"], 0.01)


class TestCalibracion(unittest.TestCase):
    def test_sin_tabla_no_cambia(self):
        p = np.array([[0.8, 0.1, 0.1]])
        np.testing.assert_allclose(station_gbm._calibrated_probs(p, None), p)

    def test_baja_la_confianza_extrema(self):
        """Un 99,5 % bruto no puede mostrarse como 99 % si el acierto medido es 75 %."""
        cal = [
            {"bin": "55-70", "n_pct": 1.0, "confidence": 62.4, "accuracy": 45.0},
            {"bin": "85-101", "n_pct": 96.5, "confidence": 99.5, "accuracy": 74.8},
        ]
        p = np.array([[0.005, 0.005, 0.99], [0.6, 0.3, 0.1]])
        out = station_gbm._calibrated_probs(p, cal)
        self.assertAlmostEqual(out.sum(axis=1).max(), 1.0, places=6)
        self.assertTrue((out >= 0.01).all())
        self.assertLess(out[0].max(), 0.80)
        self.assertGreater(out[0].max(), 0.65)
        self.assertEqual(int(np.argmax(out[0])), 2)
        self.assertAlmostEqual(out[0, 2] + out[0, 0] + out[0, 1], 1.0, places=6)


if __name__ == "__main__":
    unittest.main()
