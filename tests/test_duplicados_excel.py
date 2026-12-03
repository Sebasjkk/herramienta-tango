"""Duplicados: el Excel del inventario dice cual codigo se usa."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from herramienta_tango import duplicados, xlsx

TEXTO, NUMERO = "texto", "numero"


def libro():
    return xlsx.escribir_libro([
        ("Inv. Polvo", [("Tipo", TEXTO), ("Cantidad", NUMERO), ("SAP", NUMERO), ("Descripcion", TEXTO)],
         [["Polvo", 55, 1000125, "METCO 130"]]),
        ("Inv. Repuesto", [("Tipo", TEXTO), ("Cantidad", NUMERO), ("SAP", TEXTO), ("Descripcion", TEXTO)],
         [["Repuesto", 6, "0039812", "BELT"], ["Repuesto", 1, "*", "basura"]]),
        ("Egresos", [("Numero", NUMERO), ("Cliente", TEXTO), ("SAP", NUMERO), ("Descripcion", TEXTO), ("Fecha Recepc", NUMERO), ("Fecha entrega", NUMERO)],
         [[1, "A", 1000125, "METCO 130", 45000, 45010], [2, "B", 1000125, "METCO 130", 46000, None], [3, "C", 39812, "BELT", 44000, None]]),
        ("Ingresos", [("Fecha Ingreso", NUMERO), ("SAP", NUMERO)], [[45500, 1000125]]),
    ])


class LeerExcel(unittest.TestCase):
    def test_codigos_hojas_y_fechas(self):
        c = duplicados.leer_excel(libro())
        m = c["1000125"]
        self.assertTrue(m["numero"])
        self.assertEqual(m["escritos"], [])
        self.assertEqual(m["movimientos"], 3)
        self.assertEqual(m["ultima"], "2025-12-09")          # serie 46000
        self.assertEqual(m["inventario"], 55)
        self.assertEqual(m["hojas"], {"Inv. Polvo": 1, "Egresos": 2, "Ingresos": 1})
        b = c["39812"]
        self.assertEqual(b["escritos"], ["0039812"])
        self.assertTrue(b["numero"])                           # en Egresos esta como numero
        self.assertNotIn("*", c)

    def test_sin_columna_sap(self):
        sin = xlsx.escribir_libro([("Hoja", [("Codigo", TEXTO)], [["X"]])])
        with self.assertRaises(duplicados.PedidoInvalido):
            duplicados.leer_excel(sin)

    def test_guardar_y_quitar(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(duplicados, "ruta_excel", return_value=Path(d) / "x.json"):
            r = duplicados.guardar_excel(libro(), "Inventario.xls", "Ana")
            self.assertEqual((r["codigos"], r["con_movimientos"]), (2, 2))
            self.assertEqual(duplicados._leer_guardado()["quien"], "Ana")
            duplicados.quitar_excel()
            self.assertIsNone(duplicados._leer_guardado())


class Recomendar(unittest.TestCase):
    def setUp(self):
        self.codigos = duplicados.leer_excel(libro())

    def grupo(self, *codigos, ultimos=None):
        return [{"codigo": c, "excel": duplicados.en_excel(c, self.codigos), "ultimo_tango": (ultimos or {}).get(c)} for c in codigos]

    def test_escrito_igual_gana(self):
        g = self.grupo("39812", "0039812")
        self.assertTrue(g[1]["excel"]["exacto"])
        self.assertFalse(g[0]["excel"]["exacto"])
        self.assertEqual(duplicados.recomendar(g), "0039812")
        self.assertEqual(duplicados.motivo_recomendado(g[1], g), "es el que figura en el Excel")

    def test_como_numero_decide_tango(self):
        # 1000125 en el Excel es un numero: puede ser 1000125 o 01000125. Decide el ultimo movimiento en Tango.
        g = self.grupo("1000125", "01000125", ultimos={"1000125": "2024-01-01", "01000125": "2026-11-01"})
        self.assertEqual(duplicados.recomendar(g), "01000125")
        self.assertEqual(duplicados.motivo_recomendado(g[1], g), "tiene el último movimiento en Tango")

    def test_solo_uno_figura(self):
        g = self.grupo("1000125", "ZZ999")
        self.assertEqual(duplicados.recomendar(g), "1000125")

    def test_sin_datos_no_recomienda(self):
        self.assertIsNone(duplicados.recomendar(self.grupo("AA1", "0AA1")))
        g = self.grupo("1000125", "01000125")                # empatan y no hay Tango
        self.assertIsNone(duplicados.recomendar(g))


if __name__ == "__main__":
    unittest.main()
