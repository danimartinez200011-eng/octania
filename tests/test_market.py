"""Pruebas del mercado en vivo: lectura de Yahoo y respaldo de FRED."""
import unittest
from unittest import mock

from app import market


class TestLecturaYahoo(unittest.TestCase):
    def test_lee_precio_y_cierre_anterior(self):
        payload = {"chart": {"result": [{
            "meta": {"regularMarketPrice": 83.81, "chartPreviousClose": 84.77,
                     "regularMarketTime": 1797433925, "currency": "USD"},
            "indicators": {"quote": [{"close": [84.0, 83.81]}]},
        }]}}
        q = market._parse_chart(payload)
        self.assertEqual(q["value"], 83.81)
        self.assertEqual(q["prev"], 84.77)
        self.assertLess(q["change"], 0)
        self.assertEqual(q["currency"], "USD")
        self.assertTrue(q["as_of"].startswith("2025-") or q["as_of"].startswith("2026-"))

    def test_usa_ultimos_cierres_si_falta_el_precio(self):
        payload = {"chart": {"result": [{
            "meta": {},
            "indicators": {"quote": [{"close": [84.0, None, 83.2]}]},
        }]}}
        q = market._parse_chart(payload)
        self.assertEqual(q["value"], 83.2)
        self.assertEqual(q["prev"], 84.0)

    def test_respuesta_vacia_falla(self):
        with self.assertRaises(ValueError):
            market._parse_chart({"chart": {"result": []}})


class TestMercado(unittest.TestCase):
    def setUp(self):
        market._CACHE.update({"at": 0.0, "data": None})

    def test_cae_a_fred_si_yahoo_falla(self):
        rows = [("2026-12-14", 84.0), ("2026-12-15", 83.0)]
        with mock.patch.object(market, "_fetch_yahoo", side_effect=OSError("sin red")):
            with mock.patch.object(market.sources, "load_fred", return_value=rows):
                q = market.live_quotes(force=True)
        self.assertTrue(q["ok"])
        self.assertTrue(q["stale"])
        self.assertEqual(q["brent"]["source"], "FRED (último cierre diario)")
        self.assertIn("crude_cost_eur_l", q)

    def test_calcula_coste_en_euros(self):
        b = {"value": 80.0, "prev": 80.0, "change": 0.0, "change_pct": 0.0,
             "as_of": None, "currency": "USD", "source": "Yahoo Finance"}
        e = {"value": 1.10, "prev": 1.10, "change": 0.0, "change_pct": 0.0,
             "as_of": None, "currency": "USD", "source": "Yahoo Finance"}
        def fake_one(name, force=False):
            return dict(b if name == "brent" else e)

        with mock.patch.object(market, "_one", side_effect=fake_one):
            q = market.live_quotes(force=True)
        self.assertAlmostEqual(q["crude_cost_eur_l"], round(80.0 / 158.987 * 1.10, 4))
        self.assertEqual(q["pressure"], "flat")
        self.assertFalse(q["stale"])


if __name__ == "__main__":
    unittest.main()
