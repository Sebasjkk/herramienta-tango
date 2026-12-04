"""Trazabilidad de partidas, ordenes de compra, descuentos en facturas y precios cambiados fuera de la Herramienta."""
import os
import unittest
from datetime import date
from unittest import mock

from herramienta_tango import base_tango, fuera_app


class Trazabilidad(unittest.TestCase):
    def test_arma_clientes_saldos_y_signos(self):
        datos = {
            "tabla": "STA09",
            "partidas": [{"N_PARTIDA": "761", "N_DESPACHO": "26001IC04", "ID_CARPETA": 31, "FECHA": "2026-05-01"}],
            "saldos": [{"COD_ARTICU": "PZ1", "DESCRIPCION": "POLVO", "N_PARTIDA": "761", "DEPOSITO": "CENTRAL", "CANTIDAD": 15}],
            "movimientos": [
                {"COD_ARTICU": "PZ1", "N_PARTIDA": "761", "CANTIDAD": 10, "TIPO_MOV": "S", "T_COMP": "REM", "N_COMP": "R000800000123",
                 "FECHA": "2026-06-01", "COD_TERCERO": "C1", "CLIENTE": "ACME"},
                {"COD_ARTICU": "PZ1", "N_PARTIDA": "761", "CANTIDAD": 4, "TIPO_MOV": "E", "T_COMP": "DEV", "N_COMP": "X000800000009",
                 "FECHA": "2026-06-10", "COD_TERCERO": "C1", "CLIENTE": "ACME"},
                {"COD_ARTICU": "PZ1", "N_PARTIDA": "761", "CANTIDAD": 5, "TIPO_MOV": None, "T_COMP": "FAC", "N_COMP": "A000800000777",
                 "FECHA": "2026-07-01", "COD_TERCERO": "C2", "CLIENTE": "OTRA"},
                {"COD_ARTICU": "PZ1", "N_PARTIDA": "761", "CANTIDAD": 34, "TIPO_MOV": "E", "T_COMP": "DES", "N_COMP": "D1",
                 "FECHA": "2026-05-01", "COD_TERCERO": "P1", "PROVEEDOR": "ZINC LTD"},
            ],
        }
        r = base_tango.armar_traza(datos, "761")
        self.assertEqual(r["saldo_total"], 15)
        self.assertTrue(r["movimientos_leidos"])
        cant = {m["t_comp"]: m["cantidad"] for m in r["movimientos"]}
        self.assertEqual(cant, {"REM": -10, "DEV": 4, "FAC": -5, "DES": 34})     # FAC sin TIPO_MOV: salida
        clientes = {c["codigo"]: c for c in r["clientes"]}
        self.assertEqual(clientes["C1"]["cantidad"], 6)                          # 10 salieron, 4 volvieron
        self.assertEqual(clientes["C2"]["cantidad"], 5)
        self.assertEqual(r["clientes"][0]["codigo"], "C1")
        self.assertNotIn("P1", clientes)                                         # el proveedor no es cliente
        self.assertEqual(r["partidas"][0]["despacho"], "26001IC04")

    def test_articulo_entro_salio_y_a_quien(self):
        g = lambda t, mov, cod, cant, n, ult, **k: {"T_COMP": t, "TIPO_MOV": mov, "COD": cod, "CANTIDAD": cant, "COMPROBANTES": n,
                                                     "RENGLONES": n, "PRIMERA": "2026-01-05", "ULTIMA": ult, **k}
        datos = {"consulta": 0, "grupos": [
            g("REM", "S", "C1", 10, 2, "2026-06-01", CLIENTE="ACME"),
            g("FAC", None, "C1", 5, 1, "2026-07-01", CLIENTE="ACME"),              # sin TIPO_MOV: factura sale
            g("DEV", "E", "C1", 3, 1, "2026-07-10", CLIENTE="ACME"),
            g("REM", "S", "C2", 4, 1, "2026-05-01", CLIENTE="OTRA"),
            g("RCO", "E", "P1", 30, 2, "2026-04-01", PROVEEDOR="ZINC LTD", CLIENTE="ZINC CLIENTE"),
            g("AJU", "S", "", 2, 1, "2026-03-01"), g("AJU", "E", "", 1, 1, "2026-03-02"),
            g("TRA", "S", "", 7, 1, "2026-02-01"), g("TRA", "E", "", 7, 1, "2026-02-01"),
        ], "movimientos": [
            {"C_T_COMP": "REM", "C_N_COMP": "R000800000123", "C_FECHA": "2026-06-01", "C_COD": "C1", "CLIENTE": "ACME",
             "TIPO_MOV": "S", "CANTIDAD": 6, "COD_DEPOSI": "1", "N_PARTIDA": "761"},
            {"C_T_COMP": "TRA", "C_N_COMP": "X1", "C_FECHA": "2026-02-01", "C_COD": "", "TIPO_MOV": "E", "CANTIDAD": 7, "COD_DEPOSI": "2"},
        ]}
        r = base_tango.armar_traza_articulo(datos, "PZ1", "1900-01-01", "2026-12-03")
        self.assertIsNone(r["desde"])
        self.assertEqual((r["totales"]["entro"], r["totales"]["salio"], r["totales"]["ajustes"]), (33, 19, -1))   # DEV entra; TRA no cuenta
        cli = {c["codigo"]: c for c in r["clientes"]}
        self.assertEqual((cli["C1"]["salio"], cli["C1"]["entro"], cli["C1"]["comprobantes"]), (15, 3, 4))
        self.assertEqual(r["clientes"][0]["codigo"], "C1")
        self.assertEqual([(p["nombre"], p["entro"]) for p in r["proveedores"]], [("ZINC LTD", 30)])         # entra: es proveedor
        self.assertEqual(r["movimientos_total"], 11)
        self.assertEqual([(m["cantidad"], m["tercero"], m["partida"]) for m in r["movimientos"]], [(-6, "ACME", "761"), (7, "", "")])
        self.assertEqual(r["movimientos"][0]["numero"], "R 0008-00000123")

    def test_articulo_valida_fechas(self):
        with self.assertRaises(ValueError):
            base_tango.traza_articulo("PZ1", "2026-13-01", "")
        with self.assertRaises(ValueError):
            base_tango.traza_articulo("PZ1", "2026-06-01", "2026-01-01")
        with self.assertRaises(ValueError):
            base_tango.traza_articulo("PZ1'--", "", "")

    def test_sin_tabla_de_partidas(self):
        r = base_tango.armar_traza({"tabla": None, "partidas": [], "saldos": [], "movimientos": []}, "1")
        self.assertFalse(r["movimientos_leidos"])

    def test_valida_el_texto(self):
        for malo in ("", "1'; DROP TABLE x--", "a" * 31):
            with self.assertRaises(ValueError):
                base_tango._validar_partida(malo)
        self.assertEqual(base_tango._validar_partida(" 26001IC04-1 "), "26001IC04-1")


class OrdenesCompra(unittest.TestCase):
    def datos(self):
        return {"columnas_cab": ["ID_CPA35", "N_ORDEN_CO"], "columnas_ren": ["ID_CPA35", "COD_ARTICU"], "enlace": "ID_CPA35",
                "cabeceras": [
                    {"ID_CPA35": 1, "N_ORDEN_CO": "OC1", "FEC_EMISIO": "2026-10-01", "FEC_ENTREG": "2026-11-01", "COD_PROVEE": "P1", "NOMBRE_PROVEEDOR": "UNO"},
                    {"ID_CPA35": 2, "N_ORDEN_CO": "OC2", "FEC_EMISIO": "2026-11-20", "FEC_ENTREG": "2026-12-20", "COD_PROVEE": "P2", "NOMBRE_PROVEEDOR": "DOS"},
                    {"ID_CPA35": 3, "N_ORDEN_CO": "OC3", "FEC_EMISIO": "2026-09-01", "FEC_ENTREG": "2026-09-15", "COD_PROVEE": "P1"},
                    {"ID_CPA35": 4, "N_ORDEN_CO": "OC4", "FEC_EMISIO": "2026-09-01", "ANULADA": True},
                ],
                "renglones": [
                    {"ID_CPA35": 1, "COD_ARTICU": "A", "CANT_PEDID": 100, "CANT_RECIB": 40, "PRECIO_PAN": 2},
                    {"ID_CPA35": 1, "COD_ARTICU": "B", "CANT_PEDID": 10, "CANT_RECIB": 10, "PRECIO_PAN": 5},
                    {"ID_CPA35": 2, "COD_ARTICU": "C", "CANT_PEDID": 5, "CANT_PENDI": 5},
                    {"ID_CPA35": 3, "COD_ARTICU": "D", "CANT_PEDID": 5, "CANT_RECIB": 5},      # cumplida
                    {"ID_CPA35": 4, "COD_ARTICU": "E", "CANT_PEDID": 5, "CANT_RECIB": 0},      # anulada
                ]}

    def test_pendientes_y_atraso(self):
        r = base_tango.armar_ordenes(self.datos(), "2026-12-03")
        self.assertTrue(r["leidas"])
        self.assertEqual([o["numero"] for o in r["ordenes"]], ["OC1", "OC2"])     # la atrasada primero
        oc1 = r["ordenes"][0]
        self.assertEqual(oc1["dias_atraso"], 32)
        self.assertEqual(oc1["pendientes"], 1)
        self.assertEqual(oc1["importe_pendiente"], 120)
        self.assertEqual(oc1["renglones"][0]["recibida"], 40)
        self.assertIsNone(r["ordenes"][1]["dias_atraso"])
        self.assertEqual(r["ordenes"][1]["renglones"][0]["recibida"], 0)       # sale de pedida - pendiente

    def test_sin_tablas(self):
        r = base_tango.armar_ordenes({"columnas_cab": [], "columnas_ren": [], "candidatas": ["CPA99"]})
        self.assertFalse(r["leidas"])
        self.assertEqual(r["diagnostico"]["candidatas"], ["CPA99"])


class Descuentos(unittest.TestCase):
    def test_agrupa_por_factura(self):
        r = base_tango.armar_descuentos({
            "col_cab": "PORC_BONIF", "col_ren": "PORC_BONIF",
            "cabeceras": [{"T_COMP": "FAC", "N_COMP": "A000800000001", "FECHA": "2026-11-01", "COD_CLIENT": "C1", "CLIENTE": "ACME", "PORC": 12, "IMPORTE": 1000}],
            "renglones": [{"T_COMP": "FAC", "N_COMP": "A000800000001", "FECHA": "2026-11-01", "COD_CLIENT": "C1", "CLIENTE": "ACME", "COD_ARTICU": "X", "PORC": 30},
                          {"T_COMP": "FAC", "N_COMP": "A000800000002", "FECHA": "2026-11-05", "COD_CLIENT": "C2", "CLIENTE": "B", "COD_ARTICU": "Y", "PORC": 15}]})
        self.assertEqual([f["numero"] for f in r["facturas"]], ["A 0008-00000002", "A 0008-00000001"])
        f1 = r["facturas"][1]
        self.assertEqual((f1["bonificacion_general"], f1["mayor"], len(f1["renglones"])), (12, 30, 1))
        self.assertIsNone(r["aviso"])

    def test_sin_columna(self):
        r = base_tango.armar_descuentos({"col_cab": None, "col_ren": None})
        self.assertIn("bonificación", r["aviso"])

    def test_valida_parametros(self):
        with self.assertRaises(ValueError):
            base_tango._validar_descuentos(0, 10)
        with self.assertRaises(ValueError):
            base_tango._validar_descuentos(90, 0)
        with self.assertRaises(ValueError):
            base_tango.descuentos_facturas(90, "1; DROP")


class PreciosFuera(unittest.TestCase):
    def test_descuenta_lo_hecho_desde_la_herramienta(self):
        listas = [{"ID_GVA10": 1, "NOMBRE_LIS": "MAYORISTA", "MON_CTE": True}, {"ID_GVA10": 2, "NOMBRE_LIS": "DOLARES", "MON_CTE": False}]
        renglones = [
            {"ID_GVA10": 1, "COD_STA11": "A", "PRECIO": 10, "FECHA_MODI": "2026-12-01T00:00:00"},   # cambiado desde la Herramienta
            {"ID_GVA10": 1, "COD_STA11": "B", "PRECIO": 11, "FECHA_MODI": "2026-12-01T00:00:00"},   # en Tango
            {"ID_GVA10": 2, "COD_STA11": "C", "PRECIO": 12, "FECHA_MODI": "2026-11-20T00:00:00"},   # ajuste en bloque
            {"ID_GVA10": 1, "COD_STA11": "D", "PRECIO": 13, "FECHA_MODI": "2026-10-01T00:00:00"},   # viejo
            {"ID_GVA10": 2, "COD_STA11": "E", "PRECIO": 14, "FECHA_MODI": "2026-11-25T00:00:00"},   # lista restaurada
        ]
        registro = [
            {"fecha": "2026-12-01T10:00:00", "accion": "cambiar precio", "lista": "MAYORISTA", "articulo": "A"},
            {"fecha": "2026-11-20T18:00:00", "accion": "ajuste de precios", "cambios": [{"lista": "DOLARES", "articulo": "C"}]},
            {"fecha": "2026-11-24T23:50:00", "accion": "restaurar lista", "lista": "DOLARES"},
        ]
        r = fuera_app.armar(renglones, listas, registro, 30, hoy=date(2026, 12, 3))
        self.assertEqual([c["codigo"] for c in r["cambios"]], ["B"])
        self.assertEqual(r["cambios"][0]["lista"], "MAYORISTA")
        self.assertEqual(r["registro_desde"], "2026-11-20")

    def test_valida_dias(self):
        with self.assertRaises(ValueError):
            fuera_app.precios_fuera(None, 0)


class EnDemo(unittest.TestCase):
    def test_datos_inventados(self):
        with mock.patch.dict(os.environ, {"HERRAMIENTA_TANGO_DEMO": "1"}):
            from herramienta_tango import demo_base
            p = demo_base._cliente().partidas[0]["PARTIDA"]
            self.assertTrue(base_tango.traza_partida(p)["clientes"])
            self.assertTrue(base_tango.ordenes_compra()["ordenes"])
            self.assertIn("facturas", base_tango.descuentos_facturas(90, 10))
            self.assertTrue(base_tango.movimientos_articulo(demo_base._cliente().articulos[0]["COD_STA11"]))


if __name__ == "__main__":
    unittest.main()
