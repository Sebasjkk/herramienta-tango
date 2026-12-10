"""Generador de SAP para productos propios (familias del Inventario Metco)."""
import unittest

from herramienta_tango import saps
from herramienta_tango.precios import PedidoInvalido

ARTS = [("9000001", "ALAMBRE PARA METALIZACION AL"), ("9000730", "ALAM. PARA METALIZACION 316"),
        ("9000899", "ALAMBRE X"), ("9001000", "ALAMBRE AL 1000"),
        ("3000200", "Zinc 2.00 mm"), ("3000201", "Zinc 2.00 mm Continuo"), ("3000317", "Zinc 3,17"),
        ("3001160", "Zinc 1,6 mm"), ("4000014", "GRANALLA BTR # 14"), ("1000125", "METCO 130"), ("AA0025", "otro")]


class TestSaps(unittest.TestCase):
    def test_alambre_va_el_siguiente(self):
        r = saps.sugerir("alambre", ARTS)
        self.assertEqual(r["codigo"], "9000900")                    # 9001000 no es de la familia
        self.assertEqual([x["codigo"] for x in r["existentes"]], ["9000001", "9000730", "9000899"])

    def test_alambre_primero(self):
        self.assertEqual(saps.sugerir("alambre", [])["codigo"], "9000001")

    def test_zinc_por_diametro(self):
        r = saps.sugerir("zinc", ARTS, "2,5")
        self.assertEqual((r["codigo"], r["aviso"]), ("3000250", ""))
        self.assertIn("3001160", [x["codigo"] for x in r["existentes"]])  # los anteriores a la regla se ven

    def test_zinc_ocupado_propone_variante(self):
        r = saps.sugerir("zinc", ARTS, "2")
        self.assertEqual(r["codigo"], "3000202")                    # 200 y 201 ocupados
        self.assertIn("3000200 (Zinc 2.00 mm)", r["aviso"])

    def test_granalla(self):
        self.assertEqual(saps.sugerir("granalla", ARTS, "24")["codigo"], "4000024")
        self.assertEqual(saps.sugerir("granalla", ARTS, "14")["codigo"], "4000015")

    def test_errores(self):
        for fam, medida, texto in (("x", None, "familia"), ("zinc", "", "Falta la medida"), ("zinc", "abc", "número"),
                                   ("zinc", "3,175", "decimales"), ("zinc", "12", "rango"), ("granalla", "0", "rango")):
            with self.subTest(fam=fam, medida=medida), self.assertRaises(PedidoInvalido) as e:
                saps.sugerir(fam, ARTS, medida)
            self.assertIn(texto, str(e.exception))

    def test_familias(self):
        self.assertEqual([f["id"] for f in saps.familias()], ["alambre", "zinc", "granalla"])


if __name__ == "__main__":
    unittest.main()
