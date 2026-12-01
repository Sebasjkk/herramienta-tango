"""
Ajuste de stock manual: validacion, guardado y planilla de Ajustes de stock para Tango.
La plantilla se simula igual que en test_recuentos.
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from herramienta_tango import xlsx
from herramienta_tango.ajustes import Ajustes, limpiar
from herramienta_tango.precios import PedidoInvalido
from test_recuentos import plantilla_ajuste


def renglon(codigo="4000514", partida="L1", tango=30, real=10, **extra):
    return {"codigo": codigo, "partida": partida, "descripcion": "Polvo", "unidad": "KG", "tango": tango, "real": real, **extra}


class TestLimpiar(unittest.TestCase):
    def test_diferencia_y_sin_cambios_fuera(self):
        filas = limpiar([renglon(), renglon(partida="L2", tango=5, real=5), renglon(codigo="SINPART", partida="", tango=0, real="2,5")])
        self.assertEqual([(f["codigo"], f["partida"], f["diferencia"]) for f in filas],
                         [("4000514", "L1", -20.0), ("SINPART", "", 2.5)])

    def test_repetido_vale_el_ultimo(self):
        filas = limpiar([renglon(real=10), renglon(real=12)])
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0]["real"], 12.0)

    def test_tango_negativo_se_acepta(self):
        self.assertEqual(limpiar([renglon(tango=-3, real=0)])[0]["diferencia"], 3.0)

    def test_errores(self):
        for malo in ([], None, [renglon(real=-1)], [renglon(real="")], [renglon(real="diez")], [renglon(codigo="")],
                     [renglon(real=30)]):
            with self.assertRaises(PedidoInvalido, msg=repr(malo)):
                limpiar(malo)


class TestAjustes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.reg = Ajustes(self.dir / "ajustes_stock.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_crear_guarda_quien_y_numera(self):
        a = self.reg.crear([renglon()], "  merma   en polvos ", "Ana (10.0.0.2)")
        b = self.reg.crear([renglon(real=40)], "", "Ana (10.0.0.2)")
        self.assertEqual((a["id"], b["id"]), (1, 2))
        self.assertEqual(a["nota"], "merma en polvos")
        self.assertEqual(self.reg.uno(1)["creado_por"], "Ana (10.0.0.2)")
        self.assertEqual([x["id"] for x in Ajustes(self.reg.ruta).todos()], [2, 1])
        with self.assertRaises(PedidoInvalido):
            self.reg.uno(9)

    def test_planilla(self):
        ruta = self.dir / "plantilla.xlsx"
        ruta.write_bytes(plantilla_ajuste())
        a = self.reg.crear([renglon(), renglon(codigo="1000100", partida="NUEVO-1", tango=0, real=3, unidad="UNI", nueva=True),
                            renglon(codigo="SINPART", partida="", tango=1, real=6, unidad="UNI")], "", "Ana")
        hoja = xlsx.leer(self.reg.planilla(a["id"], ruta))["Artículos y partidas"]
        self.assertEqual(hoja[1][:9], ["1000100", "Polvo", "Entrada", " 1", "Si", "NUEVO-1", None, "UNI", 3.0])
        self.assertEqual(hoja[2][:9], ["4000514", "Polvo", "Salida", " 1", "Si", "L1", None, "KG", 20.0])
        self.assertEqual(hoja[3][:9], ["SINPART", "Polvo", "Entrada", " 1", "No", None, None, "UNI", 5.0])
        self.assertEqual(len(hoja), 4)

    def test_sin_plantilla(self):
        a = self.reg.crear([renglon()], "", "Ana")
        with self.assertRaises(PedidoInvalido):
            self.reg.planilla(a["id"], self.dir / "no-esta.xlsx")


class TestDesdeInventario(unittest.TestCase):
    def test_solo_lo_que_difiere(self):
        from herramienta_tango.ajustes import desde_inventario
        from test_xls import INVENTARIO, Servicio, armar_xls
        r = desde_inventario(armar_xls(INVENTARIO), Servicio(), "Inventario Metco 2026.xls")
        f = {x["codigo_tango"] or x["codigo_excel"] or x["descripcion_excel"]: x for x in r["filas"]}
        self.assertNotIn("01000125", f)                                       # coincide: solo se cuenta
        self.assertEqual(r["resumen"]["estados"]["Coincide"], 2)
        self.assertEqual((f["1000300"]["estado"], f["1000300"]["excel_en_unidad_tango"], f["1000300"]["tango_central"]),
                         ("Tango tiene menos", 10.5, 8.5))
        self.assertEqual(f["1000500"]["estado"], "Revisar unidad")
        self.assertEqual(f["ZINC9"]["estado"], "Solo en Tango")
        self.assertEqual(r["resumen"]["archivo"], "Inventario Metco 2026.xls")

    def test_no_es_inventario(self):
        from herramienta_tango.ajustes import desde_inventario
        from test_xls import Servicio
        otro = xlsx.escribir_libro([("Hoja1", [("A", "texto")], [["x"]])])
        with self.assertRaises(PedidoInvalido):
            desde_inventario(otro, Servicio())


if __name__ == "__main__":
    unittest.main()
