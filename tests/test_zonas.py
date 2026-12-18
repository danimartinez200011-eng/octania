"""Pruebas de las zonas: comunidades autónomas, provincias y gasolineras."""
import unittest

from app import config, sources


class TestZonas(unittest.TestCase):
    def test_hay_19_comunidades(self):
        self.assertEqual(len(config.CCAA), 19)
        codes = [c for _, c in config.CCAA.values()]
        self.assertEqual(len(set(codes)), 19)
        self.assertTrue(all(len(c) == 2 and c.isdigit() for c in codes))

    def test_hay_52_provincias_y_todas_tienen_comunidad(self):
        self.assertEqual(len(config.PROVINCES), 52)
        for slug, (name, ine, ccaa) in config.PROVINCES.items():
            self.assertIn(ccaa, config.CCAA, f"{slug} apunta a una comunidad que no existe")
            self.assertTrue(name)
            self.assertEqual(len(ine), 2)

    def test_todas_las_comunidades_tienen_provincia(self):
        usadas = {c for _, _, c in config.PROVINCES.values()}
        self.assertEqual(usadas, set(config.CCAA))

    def test_ayudas(self):
        self.assertEqual(config.ine_of("madrid"), "28")
        self.assertEqual(config.ccaa_of("madrid"), "comunidad-de-madrid")
        self.assertEqual(config.ccaa_of("barcelona"), "cataluna")
        self.assertIsNone(config.ine_of("narnia"))


class TestGasolineras(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.rows = sources.load_stations()
        except Exception:
            cls.rows = []

    def test_listado(self):
        if not self.rows:
            self.skipTest("sin volcado del Ministerio")
        self.assertGreater(len(self.rows), 5000)
        est = self.rows[0]
        for k in ("id", "rotulo", "localidad", "provincia", "ccaa", "prices"):
            self.assertIn(k, est)

    def test_precios_razonables(self):
        if not self.rows:
            self.skipTest("sin volcado del Ministerio")
        for est in self.rows[:2000]:
            for v in est["prices"].values():
                self.assertTrue(0.3 < v < 4.0)

    def test_todas_las_comunidades_aparecen(self):
        if not self.rows:
            self.skipTest("sin volcado del Ministerio")
        codes = {e["ccaa"] for e in self.rows}
        for slug, (name, code) in config.CCAA.items():
            self.assertIn(code, codes, f"{name} no tiene gasolineras en el volcado")


if __name__ == "__main__":
    unittest.main()
