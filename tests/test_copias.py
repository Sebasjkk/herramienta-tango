"""
Copias de seguridad de los datos de la Herramienta.
"""

import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from herramienta_tango import copias


class TestCopias(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        raiz = Path(self.tmp.name)
        self.datos = raiz / "HerramientaTango"
        self.datos.mkdir()
        for nombre in ("recuentos.json", "actividad.jsonl", "plantilla_ajuste_stock.xlsx", "config.ini", "token.dat",
                       "herramienta_tango.log", "costos.tmp"):
            (self.datos / nombre).write_text("x", encoding="utf-8")
        self.otra = raiz / "OneDrive" / "Copias"
        self.c = copias.Copias(self.datos, self.datos / "copias", otra_carpeta=str(self.otra), guardar=3)

    def tearDown(self):
        self.tmp.cleanup()

    def test_copia_lo_de_la_herramienta_y_no_el_token(self):
        r = self.c.hacer("a mano", datetime(2026, 12, 2, 15, 0))
        self.assertEqual((r["archivos"], r["otra_carpeta"], r["error_otra"]), (4, str(self.otra), ""))
        with zipfile.ZipFile(self.datos / "copias" / r["nombre"]) as z:
            nombres = set(z.namelist())
        self.assertEqual(nombres, {"recuentos.json", "actividad.jsonl", "plantilla_ajuste_stock.xlsx", "config.ini", "LEEME.txt"})
        self.assertTrue((self.otra / r["nombre"]).is_file())
        self.assertEqual(self.c.estado()["ultima"]["nombre"], r["nombre"])

    def test_guarda_solo_las_ultimas(self):
        inicio = datetime(2026, 12, 1, 3, 0)
        for i in range(5):
            self.c.hacer("diaria", inicio + timedelta(days=i))
        self.assertEqual(len(list((self.datos / "copias").glob("*.zip"))), 3)
        self.assertEqual(len(list(self.otra.glob("*.zip"))), 3)
        self.assertEqual(self.c.estado()["cantidad"], 3)

    def test_otra_carpeta_que_falla_no_corta_la_copia(self):
        malo = Path(self.tmp.name) / "archivo"
        malo.write_text("no es carpeta", encoding="utf-8")
        c = copias.Copias(self.datos, self.datos / "copias", otra_carpeta=str(malo / "sub"), guardar=3)
        r = c.hacer("diaria")
        self.assertTrue((self.datos / "copias" / r["nombre"]).is_file())
        self.assertTrue(r["error_otra"])

    def test_cuando_toca(self):
        self.assertTrue(self.c.toca())
        self.c.hacer("diaria", datetime(2026, 12, 2, 3, 0))
        self.assertFalse(self.c.toca(datetime(2026, 12, 2, 20, 0)))
        self.assertTrue(self.c.toca(datetime(2026, 12, 3, 3, 0)))

    def test_validar_carpeta(self):
        self.assertEqual(copias.validar_carpeta(""), "")
        with self.assertRaises(copias.CopiaInvalida):
            copias.validar_carpeta("relativa/copias")
        destino = Path(self.tmp.name) / "D" / "Copias"
        self.assertEqual(copias.validar_carpeta(str(destino)), str(destino))
        self.assertTrue(destino.is_dir())


if __name__ == "__main__":
    unittest.main()
