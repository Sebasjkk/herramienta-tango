"""
Grupos de articulos (Polvos, Alambres, Repuestos, Soldadura, Otros): primero la hoja del inventario
Excel; si el articulo no esta, reglas por codigo, unidad y descripcion.
"""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent))
from herramienta_tango import xlsx
from herramienta_tango.categorias import Categorias, codigo_clave, desde_inventario, grupo_de_hoja, por_reglas
from herramienta_tango.precios import PedidoInvalido


def inventario_xlsx() -> bytes:
    """Un Inventario Metco chico, con las columnas de verdad."""
    return xlsx.escribir_libro([
        ("Inv. Alambre", [("Tipo", "texto"), ("Cantidad", "numero"), ("unidad", "texto"), ("SAP", "numero"), ("Descripcion", "texto")],
         [["Alambre", 100, "lbs", 9000050, "ALAMBRE BASE FeAl"]]),
        ("Inv. Polvo", [("Tipo", "texto"), ("Cantidad", "numero"), ("Unidad", "texto"), ("SAP", "numero"), ("Descripcion", "texto")],
         [["Polvo", 55, "Lbs", 1000125, "METCO 130"], ["Polvo", 1, "Lbs", 1066131, "esta tambien en repuestos"]]),
        ("Inv. Repuesto", [("Tipo", "texto"), ("Cantidad", "numero"), ("SAP", "texto"), ("Descripcion", "texto")],
         [["Repuesto", 0, "0029293", "BELT-533X30"], ["Repuesto", 2, "1066131", "OVAL HEAD SCREW"]]),
        ("Inv. Soldadura", [("Tipo", "texto"), ("Cantidad", "numero"), ("Unidad", "texto"), ("SAP", "numero"), ("Descripcion", "texto")],
         [["Soldadura", 28.2, "kg", 1065040, "WokaDur NiE-Tube Plus 1,6mm"]]),
        ("Egresos", [("Fecha", "texto"), ("SAP", "numero")], [["1/1/2026", 7777777]]),
    ])


class TestReglas(unittest.TestCase):
    def test_codigos_viejos(self):
        self.assertEqual(por_reglas("1PAR00356", "6P855 SIPHON PLUG", "C/U"), "Repuestos")
        self.assertEqual(por_reglas("1PWD00125", "04705 METCO 32C Pwdr 5#", "KGR"), "Polvos")
        self.assertEqual(por_reglas("1PWR00251", "42372 DIAMALLOY 2004", "KGR"), "Polvos")
        self.assertEqual(por_reglas("1WIRZ1002", "Alambre de Zinc Z100 2.00mm", "KGR"), "Alambres")
        self.assertEqual(por_reglas("2BAC00007", "4006-3001 12 TUBOS", "C/U"), "Otros")
        self.assertEqual(por_reglas("TUF 6", "TSA-78", "***"), "Otros")

    def test_por_unidad_y_descripcion(self):
        self.assertEqual(por_reglas("1000833", "4E36 LOWER DRIVE GEAR", "UNI"), "Repuestos")
        self.assertEqual(por_reglas("1063394", "UNIT 5MPE-HP POWDER FEEDER", "UNI"), "Repuestos")
        self.assertEqual(por_reglas("1000397", "METCO 447 NS", "KG"), "Polvos")
        self.assertEqual(por_reglas("1060435", "METCO 8298", "KG"), "Alambres")
        self.assertEqual(por_reglas("1030501", "ALUMINUM 1/8", "KG"), "Alambres")
        self.assertEqual(por_reglas("1031590", "Metcoloy 5 14ga 25lb (PR)", "KG"), "Alambres")
        self.assertEqual(por_reglas("1058943", "WokaDur NiE-Tube 1,6mm", "KG"), "Soldadura")
        self.assertEqual(por_reglas("X1", "", ""), "Otros")

    def test_hojas_y_codigos(self):
        self.assertEqual([grupo_de_hoja(t) for t in ("Polvo", "Alambre", "Repuesto", "Soldadura", "Obsoletos")],
                         ["Polvos", "Alambres", "Repuestos", "Soldadura", None])
        self.assertEqual(codigo_clave("01000125"), codigo_clave(1000125.0))
        self.assertEqual(codigo_clave(" wc 12 co "), "WC12CO")


class TestExcel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = Categorias(Path(self.tmp.name) / "categorias.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_lee_las_hojas_de_inventario(self):
        mapa = desde_inventario(inventario_xlsx())
        self.assertEqual(mapa, {"9000050": "Alambres", "1000125": "Polvos", "1066131": "Polvos",
                                "29293": "Repuestos", "1065040": "Soldadura"})

    def test_excel_manda_y_el_resto_por_reglas(self):
        self.assertIsNone(self.reg.info())
        r = self.reg.cargar(inventario_xlsx(), "Inventario Metco 2026.xls", "Ana (10.0.0.2)")
        self.assertEqual(r["articulos"], 5)
        self.assertEqual(r["por_grupo"]["Polvos"], 2)
        info = Categorias(self.reg.ruta).info()
        self.assertEqual((info["archivo"], info["cargado_por"], info["articulos"]), ("Inventario Metco 2026.xls", "Ana (10.0.0.2)", 5))
        art = lambda c, d, u: SimpleNamespace(codigo=c, descripcion=d, unidad=u)
        g = self.reg.grupos([art("01000125", "METCO 130", "KG"), art("0029293", "BELT", "UNI"),
                             art("1065040", "algo en unidades", "UNI"),           # el Excel gana a la unidad
                             art("1PAR00001", "11E108 O'Ring", "C/U")])
        self.assertEqual(g["grupos"], {"01000125": "Polvos", "0029293": "Repuestos", "1065040": "Soldadura", "1PAR00001": "Repuestos"})
        self.assertEqual(g["del_excel"], 3)

    def test_excel_que_no_es_inventario(self):
        otro = xlsx.escribir_libro([("Hoja1", [("A", "texto")], [["x"]])])
        with self.assertRaises(PedidoInvalido):
            self.reg.cargar(otro, "otro.xlsx", "Ana")


if __name__ == "__main__":
    unittest.main()
