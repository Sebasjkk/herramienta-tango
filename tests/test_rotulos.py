import tempfile
import unittest
from pathlib import Path

from herramienta_tango.precios import PedidoInvalido
from herramienta_tango.rotulos import Rotulos, limpiar


class TestRotulos(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = Rotulos(Path(self.tmp.name) / "rotulos.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_guardar_y_cambiar(self):
        r = self.reg.guardar({"codigo": "PN0011", "nombre": "  N1 Polvo   Base Niquel ", "peso": "2,5", "unidad": "KG"}, "Ana")
        self.assertEqual((r["nombre"], r["peso"], r["unidad"], r["antes"]), ("N1 Polvo Base Niquel", 2.5, "kg", None))
        r = self.reg.guardar({"codigo": "PN0011", "nombre": "N1", "peso": 1}, "Ana")
        self.assertEqual(r["antes"]["nombre"], "N1 Polvo Base Niquel")
        self.assertEqual(self.reg.todos()["PN0011"]["nombre"], "N1")
        self.reg.borrar("PN0011")
        self.assertEqual(self.reg.todos(), {})

    def test_datos_invalidos(self):
        for d in ({"codigo": "", "nombre": "x", "peso": 1}, {"codigo": "A", "nombre": " ", "peso": 1},
                  {"codigo": "A", "nombre": "x", "peso": 0}, {"codigo": "A", "nombre": "x", "peso": "uno"},
                  {"codigo": "A", "nombre": "x", "peso": 1, "unidad": "lb"}, {"codigo": "A", "nombre": "x" * 81, "peso": 1}):
            with self.assertRaises(PedidoInvalido):
                limpiar(d)
        with self.assertRaises(PedidoInvalido):
            self.reg.borrar("NO")


if __name__ == "__main__":
    unittest.main()
