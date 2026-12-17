"""Importaciones: en camino y precio de compra a partir de las tablas de carpetas."""

import datetime
import unittest

from base_falsa import BaseFalsa
from unittest import mock

from herramienta_tango import base_tango, importaciones

DATOS = {
    "columnas": ["ID_CARPETA", "FECHA_APER", "ESTADO", "COD_PROVEE", "MON_CTE", "COTIZACION"],
    "carpetas": [
        {"ID_CARPETA": "0000100000979", "FECHA_APER": "2026-09-22", "ESTADO": "C", "COD_PROVEE": "OERLI", "NOMBRE_PROVEEDOR": "OERLIKON METCO US",
         "MON_CTE": False, "COTIZACION": 1593.05},
        {"ID_CARPETA": "0000100000981", "FECHA_APER": "2026-11-02", "ESTADO": "A", "COD_PROVEE": "OERLI", "NOMBRE_PROVEEDOR": "OERLIKON METCO US",
         "MON_CTE": False, "COTIZACION": 1600},
    ],
    "renglones": [
        # renglon cerrado en Tango: no cuenta como en camino aunque le falte algo
        {"ID_CARPETA": "0000100000979", "COD_ARTICU": "1020646", "CANT_PEDID": 1100, "CANT_NACIO": 1094, "CANT_FACTU": 1100, "PREC_ORIG": 17.84, "CAN_EQUIVA": 1,
         "CERRADO": True},
        {"ID_CARPETA": "0000100000981", "COD_ARTICU": "1020646", "CANT_PEDID": 500, "CANT_NACIO": 0, "CANT_FACTU": 0, "PREC_ORIG": 18.5, "CAN_EQUIVA": 1},
        # comprado en libras, stock en kilos: equivalencia 0,45359237 kg por lb
        {"ID_CARPETA": "0000100000981", "COD_ARTICU": "1000125", "CANT_PEDID": 110, "CANT_NACIO": 55, "CANT_FACTU": 110, "PREC_ORIG": 34.28, "CAN_EQUIVA": 0.45359237},
        # renglon de una carpeta sin cabecera: igual se muestra
        {"ID_CARPETA": "0000100000990", "COD_ARTICU": "0039812", "CANT_PEDID": 4, "CANT_NACIO": 0, "PREC_ORIG": 0, "CAN_EQUIVA": None},
    ],
    "despachos": [{"ID_CARPETA": "0000100000979", "N_DESPACHO": "26073IC04115196E", "N_PARTIDA": "97899", "FECHA": "2026-10-16"}],
}


HOY = datetime.date(2026, 11, 30)


def _cabecera_real(idc, estado, apertura, vigencia="2027-01-01", **extra):
    """Fila de CPA65 con los nombres de columna que tiene la base de verdad."""
    fila = {"ID_CPA65": 1, "ID_CARPETA": idc, "ESTADO_CAR": estado, "FEC_APERT": apertura, "FEC_VIGENC": vigencia,
            "FEC_C_CRED": "1800-01-01", "MON_CTE": False, "MON_ORIGEN": "D.M.", "COTIZ": 1400.5, "OBSERVACIO": "PO 1",
            "COD_PROVEE": "OERLIK", "NOMBRE_PROVEEDOR": "OERLIKON METCO (US) Inc"}
    fila.update(extra)
    return fila


class TestImportaciones(unittest.TestCase):
    def test_en_camino_y_precio(self):
        r = importaciones.armar(DATOS, hoy=HOY)
        a = r["articulos"]["1020646"]
        self.assertEqual(a["en_camino"], 500)                       # solo la carpeta abierta
        self.assertEqual([c["corto"] for c in a["carpetas_en_camino"]], ["981"])
        # la 981 esta "A" (orden sin factura del proveedor): el ultimo precio de compra es el de la 979, ya facturada
        self.assertEqual((a["ultima_compra"]["corto"], a["ultima_compra"]["precio"], a["ultima_compra"]["moneda"]), ("979", 17.84, "US$"))
        self.assertEqual([c["corto"] for c in a["compras"]], ["981", "979"])  # la mas nueva primero
        self.assertEqual([c["facturada"] for c in a["compras"]], [False, True])

        b = r["articulos"]["1000125"]
        self.assertAlmostEqual(b["en_camino"], 55 * 0.45359237, places=3)     # 55 lb que faltan, en kg
        self.assertAlmostEqual(b["ultima_compra"]["precio"], 34.28 / 0.45359237, places=2)  # precio por kg (si no hay facturada, la orden)

        c = r["articulos"]["0039812"]
        self.assertEqual((c["en_camino"], c["ultima_compra"]), (4, None))     # sin precio cargado

        car = {x["corto"]: x for x in r["carpetas"]}
        self.assertEqual((car["979"]["numero"], car["979"]["cerrada"], car["979"]["proveedor"]), ("00001-00000979", True, "OERLIKON METCO US"))
        self.assertEqual(car["979"]["despachos"][0]["despacho"], "26073IC04115196E")
        self.assertFalse(car["981"]["cerrada"])
        self.assertEqual(r["columnas_carpeta"][0], "ID_CARPETA")

    def test_proveedores(self):
        datos = dict(DATOS, proveedores=[{"COD_PROVEE": "KGS", "NOM_PROVEE": "KGS SWISS  DIAMOND"},
                                         {"COD_PROVEE": "X", "NOM_PROVEE": "  "},
                                         {"COD_PROVEE": "OERLI", "NOM_PROVEE": "oerlikon metco us"}])
        p = importaciones.armar(datos, hoy=HOY)["proveedores"]
        # de Tango y de las carpetas, sin repetir (sin importar mayusculas) y en orden
        self.assertEqual(p, ["KGS SWISS DIAMOND", "oerlikon metco us"])
        self.assertEqual(importaciones.armar(DATOS, hoy=HOY)["proveedores"], ["OERLIKON METCO US"])

    def test_una_sola_fila_llega_como_objeto(self):
        r = importaciones.armar({"carpetas": DATOS["carpetas"][1], "renglones": DATOS["renglones"][1], "despachos": None}, hoy=HOY)
        self.assertEqual(r["articulos"]["1020646"]["en_camino"], 500)

    def test_columnas_reales_y_estados(self):
        """ESTADO_CAR A/V/C, FEC_APERT, FEC_VIGENC y MON_ORIGEN, como estan en la base."""
        datos = {"carpetas": [_cabecera_real("0000100000970", "A", "2026-01-19", "2026-07-19"),
                              _cabecera_real("0000100052032", "V", "2026-08-27", "2027-02-26"),
                              _cabecera_real("0201620162311", "C", "2016-11-23", MON_ORIGEN="OTRA"),
                              _cabecera_real("0000100000999", "A", "2026-10-01", MON_CTE=True)],
                 "renglones": [], "despachos": None}
        car = {x["corto"]: x for x in importaciones.armar(datos, hoy=HOY)["carpetas"]}
        self.assertEqual((car["970"]["fecha"], car["970"]["vigencia"], car["970"]["estado_texto"], car["970"]["cerrada"]),
                         ("2026-01-19", "2026-07-19", "Abierta", False))
        self.assertEqual((car["52032"]["estado_texto"], car["52032"]["cerrada"]), ("Vigente", False))
        self.assertEqual((car["20162311"]["estado_texto"], car["20162311"]["cerrada"], car["20162311"]["moneda"]), ("Cumplida", False, "Otra"))
        self.assertEqual((car["970"]["moneda"], car["999"]["moneda"]), ("US$", "$"))
        self.assertEqual(car["970"]["cotizacion"], 1400.5)
        self.assertEqual(car["970"]["referencia"], "PO 1")

    def test_carpetas_viejas_sin_movimiento(self):
        """Abiertas o vigentes sin apertura ni despacho en mas de un año: no son mercaderia en camino."""
        datos = {
            "carpetas": [_cabecera_real("0201610000704", "A", "2016-05-03"),          # orden de 2016 que nunca se cerro
                         _cabecera_real("0000100000960", "V", "2025-05-30"),          # ultimo despacho hace mas de un año
                         _cabecera_real("0000100000921", "V", "2023-03-02"),          # vieja, pero con despacho reciente
                         _cabecera_real("0000100000970", "A", "2026-01-19"),          # reciente
                         _cabecera_real("0000100000500", "A", "1800-01-01")],         # sin fecha: no se juzga
            "renglones": [
                {"ID_CARPETA": "0201610000704", "COD_ARTICU": "X", "CANT_PEDID": 50, "CANT_NACIO": 0, "PREC_ORIG": 99, "CAN_EQUIVA": 1},
                {"ID_CARPETA": "0000100000960", "COD_ARTICU": "X", "CANT_PEDID": 30, "CANT_NACIO": 20, "PREC_ORIG": 40, "CAN_EQUIVA": 1},
                {"ID_CARPETA": "0000100000921", "COD_ARTICU": "X", "CANT_PEDID": 7, "CANT_NACIO": 2, "PREC_ORIG": 41, "CAN_EQUIVA": 1},
                {"ID_CARPETA": "0000100000970", "COD_ARTICU": "X", "CANT_PEDID": 10, "CANT_NACIO": 0, "PREC_ORIG": 50, "CAN_EQUIVA": 1},
                {"ID_CARPETA": "0000100000500", "COD_ARTICU": "X", "CANT_PEDID": 1, "CANT_NACIO": 0, "PREC_ORIG": 0, "CAN_EQUIVA": 1},
            ],
            "despachos": [{"ID_CARPETA": "0000100000960", "N_DESPACHO": "D1", "N_PARTIDA": "P1", "FECHA": "2025-09-12"},
                          {"ID_CARPETA": "0000100000921", "N_DESPACHO": "D2", "N_PARTIDA": "P2", "FECHA": "2026-06-29"}],
        }
        r = importaciones.armar(datos, hoy=HOY)
        car = {x["corto"]: x for x in r["carpetas"]}
        self.assertTrue(car["10000704"]["sin_movimiento"])
        self.assertEqual((car["960"]["sin_movimiento"], car["960"]["ultimo_movimiento"]), (True, "2025-09-12"))
        self.assertEqual((car["921"]["sin_movimiento"], car["921"]["ultimo_movimiento"]), (False, "2026-06-29"))
        self.assertFalse(car["970"]["sin_movimiento"])
        self.assertEqual((car["500"]["fecha"], car["500"]["sin_movimiento"]), (None, False))
        a = r["articulos"]["X"]
        self.assertEqual(sorted(c["corto"] for c in a["carpetas_en_camino"]), ["500", "921", "970"])
        self.assertEqual(a["en_camino"], 5 + 10 + 1)
        self.assertEqual(r["dias_sin_movimiento"], importaciones.DIAS_SIN_MOVIMIENTO)

    def test_lee_de_la_base(self):
        base_tango._cache.clear()
        b = BaseFalsa([("INFORMATION_SCHEMA", [{"c": c} for c in DATOS["columnas"]]),
                       ("FROM CPA65", DATOS["carpetas"]), ("FROM CPA66", DATOS["renglones"]), ("FROM STA08", DATOS["despachos"])])
        with mock.patch.object(base_tango.sys, "platform", "win32"), \
             mock.patch.object(base_tango, "es_servidor", return_value=True), \
             b.parche():
            r = base_tango.importaciones_datos()
            base_tango.importaciones_datos()                       # segunda vez: de la cache
        n = len(b.sqls)
        self.assertEqual(len(set(b.sqls)), n)                     # una sola vuelta: lo demas sale de la cache
        script = b.todo
        self.assertIn("FROM CPA66", script)
        for palabra in ("INSERT", "UPDATE ", "DELETE", "DROP"):
            self.assertNotIn(palabra, script.upper())
        self.assertIn("1020646", r["articulos"])

    def test_lo_demas_de_la_carpeta_no_frena_si_falla(self):
        base_tango._cache.clear()
        b = BaseFalsa([("FROM CPA65", DATOS["carpetas"]), ("FROM CPA66", DATOS["renglones"]),
                       ("FROM CPA77", base_tango.ErrorSQL("Invalid object name 'CPA77'")),
                       ("FROM CPA71", [{"ID_CARPETA": "0000100000979", "COD_GASTO": "DES", "DESC_GASTO": "Gastos de Despacho", "IMPORTE": 7.92, "PENDIENTE": 0}])])
        with mock.patch.object(base_tango.sys, "platform", "win32"), \
             mock.patch.object(base_tango, "es_servidor", return_value=True), b.parche():
            r = base_tango.importaciones_datos()
        self.assertIn("CPA77", r["errores"]["comprobantes"])
        self.assertIn("GROUP BY ID_CARPETA, ID_EMBARQU", b.todo)
        car = {c["corto"]: c for c in r["carpetas"]}
        self.assertEqual(car["979"]["gastos"][0]["importe"], 7.92)
        self.assertEqual(car["979"]["comprobantes"], [])


if __name__ == "__main__":
    unittest.main()


class DemoImportaciones(unittest.TestCase):
    def test_demo_tiene_carpetas_en_cada_paso(self):
        from herramienta_tango import demo_base
        with mock.patch.dict("os.environ", {"HERRAMIENTA_TANGO_DEMO": "1"}):
            d = base_tango.importaciones_datos()
        self.assertEqual(d, demo_base.importaciones())
        carpetas = d["carpetas"]
        self.assertTrue(any(c["cerrada"] for c in carpetas))
        self.assertTrue(any(c["sin_movimiento"] for c in carpetas))
        self.assertTrue(any(not c["despachos"] and c["estado"] == "A" and not c["sin_movimiento"] for c in carpetas))
        self.assertTrue(any(x["partida"] == "" for c in carpetas for x in c["despachos"]))
        self.assertTrue(any(0 < sum(r["nacionalizado"] for r in c["renglones"]) < sum(r["pedido"] for r in c["renglones"]) for c in carpetas))
