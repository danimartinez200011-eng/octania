"""Pruebas de la actualización: estado, aprendizaje, auto-actualización y app instalable."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import db, service, sources


class TestAprendizajeEnVivo(unittest.TestCase):
    def test_error_se_mide_contra_la_prevision(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(db, "DB_PATH", Path(tmp) / "t.sqlite"):
                with db.conn() as c:
                    rows = [
                        ("2026-12-10", "2026-12-11", 1.50, 1.51, "sube", 1.515),
                        ("2026-12-11", "2026-12-12", 1.51, 1.52, "sube", 1.49),
                    ]
                    for bd, td, base, yhat, direction, actual in rows:
                        c.execute(
                            """INSERT INTO predictions(created_at, scope, fuel, horizon, base_date,
                               target_date, base_price, yhat, direction, actual, err, resolved_at)
                               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (db.now(), "nacional", "g95e5", 1, bd, td, base, yhat,
                             direction, actual, actual - yhat, db.now()))
                with db.conn() as c:
                    live = service._live_accuracy(c, "nacional", "g95e5")
        self.assertEqual(live["n"], 2)
        self.assertAlmostEqual(live["mae"], 0.0175, places=4)
        self.assertEqual(live["hit2"], 50.0)
        self.assertEqual(live["hit1"], 50.0)
        self.assertEqual(live["direction_acc"], 50.0)


class TestEstado(unittest.TestCase):
    def test_status_sin_descargar(self):
        with mock.patch.object(sources, "load_dump", side_effect=AssertionError("no descarga")), \
             mock.patch.object(sources, "load_news", side_effect=AssertionError("no descarga")):
            s = service.status()
        self.assertTrue(s["ok"])
        for k in ("prices", "news", "market", "model", "history", "database", "scheduler", "auto"):
            self.assertIn(k, s)
        self.assertEqual(s["model"]["dias"], 91)
        self.assertGreaterEqual(s["history"]["dias"], 90)


class TestAutoActualizacion(unittest.TestCase):
    def test_ciclo_completo_guarda_estado(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(db, "DB_PATH", Path(tmp) / "t.sqlite"):
                old_auto = dict(service._AUTO)
                old_sig = service._LAST_NEWS_SIGNAL.get("score")
                try:
                    fake_refresh = {"updated": ["g95e5"], "resolved": 0, "news": 3,
                                    "sources": 2, "errors": []}
                    with mock.patch.object(service, "refresh", return_value=fake_refresh), \
                         mock.patch.object(service.sources, "load_news", return_value=[]), \
                         mock.patch.object(service.sources, "news_signal", return_value={"score": 0.0}), \
                         mock.patch.object(service.station_model, "sync_today") as sync, \
                         mock.patch.object(service.market, "live_quotes",
                                           return_value={"ok": True, "stale": False}):
                        out = service.auto_update_step()
                    self.assertTrue(out["ok"])
                    sync.assert_called_once()
                    with db.conn() as c:
                        self.assertEqual(db.get_meta(c, "auto_update_ok"), "1")
                        self.assertEqual(db.get_meta(c, "auto_update_runs"),
                                         str(old_auto["runs"] + 1))
                finally:
                    service._AUTO.clear()
                    service._AUTO.update(old_auto)
                    service._LAST_NEWS_SIGNAL["score"] = old_sig

    def test_si_falla_no_rompe(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(db, "DB_PATH", Path(tmp) / "t.sqlite"):
                old_auto = dict(service._AUTO)
                try:
                    with mock.patch.object(service, "refresh", side_effect=RuntimeError("sin red")):
                        out = service.auto_update_step()
                    self.assertFalse(out["ok"])
                    self.assertIn("sin red", out["errors"][0])
                finally:
                    service._AUTO.clear()
                    service._AUTO.update(old_auto)


class TestNoticiasRobustas(unittest.TestCase):
    def test_si_la_descarga_falla_conserva_las_anteriores(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            old = [{"title": "La gasolina sube", "link": "https://x",
                    "published_at": "2026-12-16T10:00:00+00:00", "source": "Medio",
                    "score": 1.0, "tags": []}]
            (data / "news.json").write_text(json.dumps(old), encoding="utf-8")
            with mock.patch.object(sources, "DATA", data), \
                 mock.patch.object(sources, "_fetch_news_items", return_value=[]):
                got = sources.load_news(force=True)
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0]["title"], "La gasolina sube")


class TestApiYApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient

        from app import server

        cls.client = TestClient(server.app)

    def test_status_endpoint(self):
        r = self.client.get("/api/status")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["ok"])
        self.assertIn("scheduler", body)

    def test_manifest(self):
        r = self.client.get("/manifest.webmanifest")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["short_name"], "Oraculitro")
        self.assertEqual(body["display"], "standalone")
        self.assertTrue(body["icons"])

    def test_service_worker(self):
        r = self.client.get("/sw.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("fetch", r.text)
        self.assertIn("no-cache", r.headers.get("cache-control", ""))

    def test_iconos(self):
        for name in ("icon.svg", "icon-maskable.svg"):
            r = self.client.get("/static/" + name)
            self.assertEqual(r.status_code, 200)
            self.assertIn("<svg", r.text)

    def test_iconos_png(self):
        for name in ("icon-192.png", "icon-512.png", "icon-maskable-512.png",
                     "apple-touch-icon.png"):
            r = self.client.get("/static/" + name)
            self.assertEqual(r.status_code, 200, name)
            self.assertTrue(r.content.startswith(b"\x89PNG"), name)

    def test_index_con_novedades(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        for marker in ("manifest.webmanifest", "statusBar", "liveLearn", "zoneFacts",
                       "installBtn", "only24h"):
            self.assertIn(marker, r.text)

    def test_js_con_novedades(self):
        r = self.client.get("/static/app.js")
        self.assertEqual(r.status_code, 200)
        for marker in ("syncUrl", "shareStation", "loadStatus", "loadAccuracy", "serviceWorker"):
            self.assertIn(marker, r.text)

    def test_accuracy_endpoint(self):
        r = self.client.get("/api/accuracy")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("scope", body)
        self.assertIn("updated_at", body)
        for fuel in ("g95e5", "gasoleo-a"):
            self.assertIn(fuel, body)


if __name__ == "__main__":
    unittest.main()
