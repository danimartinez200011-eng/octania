"""Pruebas de integración: predicción completa, base de datos y API."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from app import db, service


def setUpModule():
    # El laboratorio debe haber dejado una configuración elegida.
    service._CACHE.clear()


class TestAnalisis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = service.analyse("g95e5", "nacional")

    def test_estructura(self):
        r = self.res
        for k in ("fuel", "current", "points", "metrics", "history", "news",
                  "recommendation", "sources", "as_of", "drivers"):
            self.assertIn(k, r)

    def test_cinco_plazos_y_orden(self):
        hs = [p["horizon"] for p in self.res["points"]]
        self.assertEqual(hs, [1, 2, 3, 7, 14])
        dates = [p["date"] for p in self.res["points"]]
        self.assertEqual(dates, sorted(dates))

    def test_banda_contiene_la_prevision(self):
        for p in self.res["points"]:
            self.assertLess(p["lo"], p["yhat"])
            self.assertLess(p["yhat"], p["hi"])
            self.assertEqual(p["lo"], round(p["lo"], 4))
            self.assertTrue(0 <= p["confidence"] <= 100)

    def test_precio_y_serie(self):
        self.assertGreater(self.res["current"], 0.5)
        self.assertEqual(len(self.res["history"]), 120)
        hist = self.res["history"]
        self.assertEqual(hist, sorted(hist, key=lambda x: x["d"]))
        self.assertAlmostEqual(hist[-1]["v"], self.res["current"], places=4)

    def test_metricas_coherentes(self):
        for h in ("1", "2", "3", "7", "14"):
            m = self.res["metrics"][h]
            self.assertGreater(m["n"], 300)
            self.assertGreaterEqual(m["coverage90"], 80)
            self.assertLessEqual(m["coverage90"], 99)
            self.assertGreater(m["mape"], 0)
            self.assertGreater(m["direction_acc"], 40)
            self.assertIn(m["set"], ("S1", "S2", "S3", "S4", "S5"))

    def test_historia_se_guarda_y_no_se_duplica(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.sqlite"
            with mock.patch.object(db, "DB_PATH", path):
                with mock.patch("app.sources._fresh", return_value=True):
                    r = service.analyse("gasoleo-a", "nacional", force=True, store=True)
                    service.analyse("gasoleo-a", "nacional", force=True, store=True)
                with db.conn() as c:
                    n = c.execute("SELECT COUNT(*) n FROM predictions").fetchone()["n"]
                    runs = c.execute("SELECT COUNT(*) n FROM runs").fetchone()["n"]
                self.assertEqual(n, 5)
                self.assertEqual(runs, 10)

    def test_aprendizaje_sin_datos_es_cero(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(db, "DB_PATH", Path(tmp) / "t.sqlite"):
                with db.conn() as c:
                    peso, aprendido = service._learn_news_weight(c, "nacional", "g95e5")
                    self.assertGreater(peso, 0.0)  # la prensa mueve desde el primer día
                    self.assertFalse(aprendido)
                    live = service._live_accuracy(c, "nacional", "g95e5")
                    self.assertEqual(live["n"], 0)


class TestComunidad(unittest.TestCase):
    """Una comunidad autónoma: serie propia, modelo propio y sus gasolineras."""

    @classmethod
    def setUpClass(cls):
        cls.res = service.analyse("g95e5", "ccaa", ccaa="ceuta")

    def test_prediccion_por_comunidad(self):
        r = self.res
        self.assertEqual(r["scope"], "ccaa")
        self.assertEqual(r["ccaa"], "ceuta")
        self.assertEqual(r["zona_nombre"], "Ceuta")
        self.assertIsNone(r["provincia"])
        self.assertEqual(len(r["points"]), 5)
        self.assertGreater(r["current"], 0.8)

    def test_gasolineras_de_la_comunidad(self):
        s = service.stations("g95e5", "ccaa", "ceuta", 7)
        self.assertEqual(s["count"], len(s["stations"]))
        self.assertGreater(s["count"], 5)
        self.assertEqual(set(s["changes"]), {"1", "2", "3", "7", "14"})
        for st in s["stations"]:
            self.assertEqual(st["provincia"], "Ceuta")
            self.assertTrue(0.3 < st["price"] < 4.0)
            self.assertTrue(0.3 < st["pred"] < 4.5)
            self.assertLess(abs(st["adj"]), 0.036)
        precios = [st["price"] for st in s["stations"]]
        self.assertEqual(precios, sorted(precios))

    def test_cada_gasolinera_tiene_su_prevision(self):
        """Las previsiones no pueden ser todas el mismo número."""
        s = service.stations("g95e5", "ccaa", "ceuta", 14)
        cambios = {st["pred_change"] for st in s["stations"]}
        self.assertGreater(len(cambios), 1, "todas las gasolineras predicen lo mismo")
        for st in s["stations"]:
            self.assertAlmostEqual(st["pred"], round(st["price"] + st["pred_change"], 3), places=3)

    def test_precio_esperado_distinto_manana(self):
        """El precio esperado de mañana cambia de una gasolinera a otra."""
        s = service.stations("g95e5", "ccaa", "ceuta", 1)
        vals = {st.get("pred_expected") for st in s["stations"]}
        self.assertNotIn(None, vals)
        self.assertGreater(len(vals), 1, "todas las gasolineras tienen el mismo precio esperado")
        for st in s["stations"]:
            self.assertAlmostEqual(st["pred_expected"],
                                   round(st["price"] + st["expected_change"], 3), places=3)

    def test_probabilidades_por_gasolinera(self):
        s = service.stations("g95e5", "ccaa", "ceuta", 7)
        if not s["station_model"].get("probabilidades"):
            self.skipTest("modelo de árboles no disponible; se usa el respaldo")
        for st in s["stations"]:
            if st.get("prob_up") is None:
                continue
            total = st["prob_down"] + st["prob_stay"] + st["prob_up"]
            self.assertAlmostEqual(total, 100.0, delta=0.6)
            self.assertTrue(0 <= st["prob_down"] <= 100)
            self.assertTrue(0 <= st["prob_stay"] <= 100)
            self.assertTrue(0 <= st["prob_up"] <= 100)
            self.assertIn(st["direction"], ("baja", "igual", "sube"))
            self.assertGreaterEqual(st["confidence"], 0)
            self.assertLessEqual(st["confidence"], 100)
            best = max((st["prob_down"], st["prob_stay"], st["prob_up"]))
            self.assertAlmostEqual(st["confidence"], round(best), delta=1)
        d = service.station_detail(s["stations"][0]["id"], "g95e5", 7, "ccaa", "ceuta")
        self.assertTrue(any("probabilidad" in r.lower() for r in d["reasons"]))

    def test_ficha_propia_de_gasolinera(self):
        s = service.stations("g95e5", "ccaa", "ceuta", 14)
        sid = s["stations"][0]["id"]
        d = service.station_detail(sid, "g95e5", 14, "ccaa", "ceuta")
        self.assertEqual(d["station"]["id"], sid)
        self.assertIn("pred", d["station"])
        self.assertIn("pred_lo", d["station"])
        self.assertIn("pred_hi", d["station"])
        self.assertGreaterEqual(len(d["reasons"]), 3)
        self.assertTrue(d["history"])
        self.assertIn("neighbors", d)
        self.assertIn("definition", d)
        self.assertEqual([x["horizon"] for x in d["forecast"]], [1, 2, 3, 7, 14])
        for x in d["forecast"]:
            self.assertIn("pred_expected", x)
            self.assertAlmostEqual(x["pred_expected"],
                                   round(d["station"]["price"] + x["expected_change"], 4),
                                   places=4)

    def test_tres_casos_baja_igual_sube(self):
        """La ficha enseña los tres casos posibles (baja, igual, sube) con su precio."""
        s = service.stations("g95e5", "ccaa", "ceuta", 1)
        if not s["station_model"].get("probabilidades"):
            self.skipTest("modelo de árboles no disponible; se usa el respaldo")
        sid = s["stations"][0]["id"]
        d = service.station_detail(sid, "g95e5", 1, "ccaa", "ceuta")
        st = d["station"]
        for campo in ("scenario_down", "scenario_stay", "scenario_up"):
            self.assertIsNotNone(st.get(campo), campo)
        self.assertLess(st["scenario_down"], st["scenario_stay"])
        self.assertLess(st["scenario_stay"], st["scenario_up"])
        self.assertAlmostEqual(st["scenario_stay"], round(st["price"], 4), places=4)
        self.assertTrue(any("tres casos posibles" in r for r in d["reasons"]))
        for x in d["forecast"]:
            for campo in ("scenario_down", "scenario_stay", "scenario_up"):
                self.assertIsNotNone(x.get(campo), f"{x['horizon']}d {campo}")
            self.assertLess(x["scenario_down"], x["scenario_stay"])
            self.assertLess(x["scenario_stay"], x["scenario_up"])
            self.assertGreater(x["prob_down"] + x["prob_stay"] + x["prob_up"], 99.0)

    def test_comunidad_invalida(self):
        with self.assertRaises(ValueError):
            service.analyse("g95e5", "ccaa", ccaa="narnia")

    def test_ambito_invalido(self):
        with self.assertRaises(ValueError):
            service.analyse("g95e5", "galaxia")

    def test_resumen_de_comunidades(self):
        r = service.regions("g95e5")
        self.assertEqual(len(r["ccaa"]), 19)
        self.assertGreater(r["total"], 5000)
        medias = [c["mean"] for c in r["ccaa"]]
        self.assertEqual(medias, sorted(medias))


class TestMapaYCerca(unittest.TestCase):
    """Mapa de gasolineras y lista de las más cercanas a una ubicación."""

    def test_coordenadas_invalidas_se_limpian(self):
        from app import sources
        rows = sources.load_stations()
        sin = [r for r in rows if r.get("lat") is None]
        # La estación que venía con (0, 0) ya no tiene coordenadas falsas.
        self.assertTrue(all(r["rotulo"] == "PETROZAL" for r in sin))
        self.assertEqual(len(sin), 1)

    def test_cerca_ordenada_y_con_prevision(self):
        r = service.nearby("g95e5", 40.4168, -3.7038, 1, 8)
        self.assertEqual(r["count"], 8)
        self.assertEqual(len(r["stations"]), 8)
        self.assertIsNotNone(r["date"])
        dists = [s["distance_km"] for s in r["stations"]]
        self.assertEqual(dists, sorted(dists))
        for s in r["stations"]:
            self.assertTrue(0.3 < s["price"] < 4.0)
            self.assertLess(s["distance_km"], 30)
            self.assertIn(s["bearing"], ("N", "NE", "E", "SE", "S", "SO", "O", "NO"))
            self.assertIsNotNone(s["lat"])
            self.assertIsNotNone(s["lng"])
            self.assertTrue(s.get("ccaa_slug"))
            if r["station_model"].get("probabilidades"):
                self.assertIsNotNone(s.get("pred_expected"))
                self.assertLess(abs(s["pred_expected"] - s["price"]), 0.08)
                total = s["prob_down"] + s["prob_stay"] + s["prob_up"]
                self.assertGreater(total, 99.0)

    def test_cerca_muy_lejos_no_devuelve_nada(self):
        r = service.nearby("g95e5", 0.0, 0.0, 1, 5)
        self.assertEqual(r["count"], 0)
        self.assertEqual(r["stations"], [])

    def test_cerca_validaciones(self):
        for args in (("g95e5", 91.0, 0.0), ("g95e5", 40.0, -181.0), ("g95e5", "x", 0.0)):
            with self.assertRaises(ValueError):
                service.nearby(args[0], args[1], args[2], 1, 5)
        with self.assertRaises(ValueError):
            service.nearby("g95e5", 40.0, -3.0, 5, 5)

    def test_ficha_usa_la_zona_real_de_la_estacion(self):
        r = service.nearby("g95e5", 40.4168, -3.7038, 1, 1)
        sid = r["stations"][0]["id"]
        d = service.station_detail(sid, "g95e5", 1, "ccaa", "ceuta")
        self.assertEqual(d["station"]["id"], sid)
        self.assertEqual(d["scope"], "ccaa")
        self.assertEqual(d["zona"], "comunidad-de-madrid")
        for n in d["neighbors"]:
            self.assertIn("lat", n)
            self.assertIn("lng", n)


class TestProvincia(unittest.TestCase):
    def test_prediccion_por_provincia(self):
        r = service.analyse("g95e5", "provincia", "madrid")
        self.assertEqual(r["scope"], "provincia")
        self.assertEqual(r["provincia"], "madrid")
        self.assertEqual(len(r["points"]), 5)
        self.assertTrue(0.8 < r["current"] < 2.6)

    def test_provincia_invalida(self):
        with self.assertRaises(ValueError):
            service.analyse("g95e5", "provincia", "narnia")


class TestConfiguracion(unittest.TestCase):
    def test_config_cubre_todo(self):
        path = Path("data/model_config.json")
        self.assertTrue(path.exists(), "falta la salida del laboratorio")
        cfg = json.loads(path.read_text(encoding="utf-8"))["best"]
        for fuel in ("g95e5", "gasoleo-a", "g98e5", "gasoleo-premium"):
            for h in ("1", "2", "3", "7", "14"):
                self.assertIn(h, cfg[fuel])
                self.assertIn(cfg[fuel][h]["family"], ("level", "delta", "ens", "mezcla"))
                self.assertIn(cfg[fuel][h]["set"], ("S1", "S2", "S3", "S4", "S5"))
                stack = cfg[fuel][h]["stack"]
                self.assertTrue(1 <= len(stack) <= 4)
                self.assertAlmostEqual(sum(s["weight"] for s in stack), 1.0, places=2)
                self.assertIn(cfg[fuel][h]["refit"], (7, 28))


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient

        from app import server

        cls.patcher = mock.patch("app.server.service.refresh", return_value={})
        cls.patcher.start()
        cls.client = TestClient(server.app)

    @classmethod
    def tearDownClass(cls):
        cls.patcher.stop()

    def test_scopes(self):
        r = self.client.get("/api/scopes")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(len(body["fuels"]), 4)
        self.assertEqual(len(body["ccaa"]), 19)
        self.assertEqual(len(body["provinces"]), 52)
        for p in body["provinces"]:
            self.assertIn(p["ccaa"], {c["slug"] for c in body["ccaa"]})

    def test_comunidad_obligatoria(self):
        self.assertEqual(self.client.get("/api/forecast?scope=ccaa").status_code, 400)

    def test_comunidad_invalida(self):
        r = self.client.get("/api/forecast?scope=ccaa&ccaa=narnia")
        self.assertEqual(r.status_code, 400)

    def test_gasolineras_plazo_invalido(self):
        r = self.client.get("/api/stations?scope=ccaa&ccaa=ceuta&horizon=5")
        self.assertEqual(r.status_code, 400)

    def test_gasolineras_sin_zona(self):
        self.assertEqual(self.client.get("/api/stations?scope=ccaa").status_code, 400)

    def test_nearby_validacion(self):
        for q in ("", "?lat=abc&lng=1", "?lat=91&lng=0", "?lat=40&lng=-181",
                  "?lat=40&lng=-3&fuel=xx", "?lat=40&lng=-3&horizon=5"):
            r = self.client.get("/api/nearby" + q)
            self.assertEqual(r.status_code, 400, q)

    def test_mapa_y_cerca_en_la_web(self):
        r = self.client.get("/")
        for marker in ("mapPanel", "nearMe", "/static/vendor/leaflet.js", "nearbyRows"):
            self.assertIn(marker, r.text)
        self.assertEqual(self.client.get("/static/vendor/leaflet.js").status_code, 200)
        self.assertEqual(self.client.get("/static/vendor/leaflet.css").status_code, 200)

    def test_cors_para_frontend_externo(self):
        r = self.client.get("/api/scopes", headers={"Origin": "https://ejemplo.github.io"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("access-control-allow-origin", r.headers)

    def test_refresh_con_espera_minima(self):
        from app import server
        server._last_manual_refresh["at"] = 0.0
        try:
            self.assertEqual(self.client.post("/api/refresh").status_code, 200)
            self.assertEqual(self.client.post("/api/refresh").status_code, 429)
        finally:
            server._last_manual_refresh["at"] = 0.0

    def test_regiones(self):
        r = self.client.get("/api/regions?fuel=g95e5")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(len(body["ccaa"]), 19)

    def test_health(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

    def test_combustible_invalido(self):
        self.assertEqual(self.client.get("/api/forecast?fuel=queroseno").status_code, 400)

    def test_provincia_obligatoria(self):
        self.assertEqual(self.client.get("/api/forecast?scope=provincia").status_code, 400)

    def test_ficha_de_estacion_parametros(self):
        self.assertEqual(self.client.get("/api/station/X?fuel=queroseno").status_code, 400)
        self.assertEqual(self.client.get("/api/station/X?horizon=5").status_code, 400)

    def test_ficha_de_estacion_inexistente(self):
        r = self.client.get("/api/station/NO-EXISTE-123")
        self.assertEqual(r.status_code, 404)

    def test_forecast_nacional(self):
        r = self.client.get("/api/forecast?fuel=g95e5&scope=nacional")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(len(body["points"]), 5)
        self.assertIn("news", body)

    def test_index_se_sirve(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Oraculitro", r.text)
        self.assertIn("themeToggle", r.text)
        self.assertIn("ticker", r.text)

    def test_live_endpoint(self):
        fake = {
            "market": {"ok": True, "brent": {"value": 80.0},
                       "eurusd": {"value": 1.1}, "crude_cost_eur_l": 0.55,
                       "pressure": "flat", "fetched_at": "2026-12-16T10:00:00+00:00"},
            "news": {"signal": {"score": 0.1, "n": 10}, "items": [],
                     "changed": False},
            "generated_at": "2026-12-16T10:00:00+00:00",
        }
        with mock.patch("app.service.live", return_value=fake):
            r = self.client.get("/api/live")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["market"]["ok"])
        self.assertIn("news", r.json())

    def test_market_endpoint(self):
        fake = {"ok": True, "brent": {"value": 80.0}, "source": "Yahoo Finance"}
        with mock.patch("app.market.live_quotes", return_value=fake):
            r = self.client.get("/api/market")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

    def test_news_force_invalida_solo_si_cambia(self):
        from app import service as svc
        old_news = svc._LAST_NEWS_SIGNAL["score"]
        svc._LAST_NEWS_SIGNAL["score"] = 0.0
        svc._CACHE[("g95e5", "nacional", "")] = (0.0, {"x": 1})
        before = len(svc._CACHE)
        try:
            with mock.patch.object(svc.sources, "load_news", return_value=[]):
                out = svc.react_to_news(force=True)
            self.assertEqual(out["signal"]["n"], 0)
            self.assertFalse(out["changed"])
            self.assertEqual(len(svc._CACHE), before)
        finally:
            svc._CACHE.clear()
            svc._LAST_NEWS_SIGNAL["score"] = old_news


if __name__ == "__main__":
    unittest.main()
