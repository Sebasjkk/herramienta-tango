"""Valorizacion del stock de Central en dolares, con el criterio de la Simulacion de costos de Tango."""

import io
import unittest

from base_falsa import BaseFalsa
import zipfile
from unittest import mock

from herramienta_tango import base_tango, valorizacion

C979, C862 = "0000100000979", "0000100000862"

DATOS = {
    "partidas": [
        {"ID_STA08": 1, "N_PARTIDA": "97899", "N_DESPACHO": "26073IC04115196E", "ID_CARPETA": C979, "FECHA": "2026-10-16"},
        {"ID_STA08": 2, "N_PARTIDA": "99999", "N_DESPACHO": "", "ID_CARPETA": "", "FECHA": "2019-05-01"},
        {"ID_STA08": 3, "N_PARTIDA": "50001", "N_DESPACHO": "16001IC04000001A", "ID_CARPETA": C862, "FECHA": "2016-03-01"},
        {"ID_STA08": 4, "N_PARTIDA": "AJV1", "N_DESPACHO": None, "ID_CARPETA": None, "FECHA": "2026-11-12"},
    ],
    "renglones": [
        {"ID_CARPETA": C979, "COD_ARTICU": "1000143", "CANT_FACTU": 1000, "CAN_EQUIVA": 1},
        {"ID_CARPETA": C862, "COD_ARTICU": "1000143", "CANT_FACTU": 10, "CAN_EQUIVA": 1},
        {"ID_CARPETA": C862, "COD_ARTICU": "EQUIPO", "CANT_FACTU": 1, "CAN_EQUIVA": None},
        # comprado en libras (110 lb), stock en kilos
        {"ID_CARPETA": C979, "COD_ARTICU": "LIBRA", "CANT_FACTU": 110, "CAN_EQUIVA": 0.45359237},
    ],
    "gastos": [
        {"ID_CARPETA": C979, "COD_ARTICU": "1000143", "COD_GASTO": "PRE", "IMPORTE": 9090, "MON_CTE": False, "COTIZACION": 1617.9},
        {"ID_CARPETA": C862, "COD_ARTICU": "1000143", "COD_GASTO": "PRE", "IMPORTE": 80, "MON_CTE": False, "COTIZACION": 15},
        # factura en pesos: se pasa a dolares con su cotizacion
        {"ID_CARPETA": C862, "COD_ARTICU": "EQUIPO", "COD_GASTO": "PRE", "IMPORTE": 3000000, "MON_CTE": True, "COTIZACION": 1000},
        {"ID_CARPETA": C979, "COD_ARTICU": "LIBRA", "COD_GASTO": "PRE", "IMPORTE": 3770.8, "MON_CTE": False, "COTIZACION": 1617.9},
        # gasto de despacho en pesos (USD 10), Tango le asigna la mitad a la partida 97899 de 1000143
        {"ID_CARPETA": C979, "COD_ARTICU": "", "COD_GASTO": "DES", "IMPORTE": 10000, "MON_CTE": True, "COTIZACION": 1000, "ID_DISTRIB": 7},
    ],
    "distribucion": [{"ID_DISTRIB": 7, "N_PARTIDA": "97899", "COD_ARTICU": "1000143", "IMPORTE": 5000}],
    "saldos": [
        {"COD_ARTICU": "1000143", "N_PARTIDA": "97899", "COD_DEPOSI": " 1", "CANTIDAD": 600, "CANT_DESPA": 1000, "COSTO_EX": 0, "ID_STA08": 1},
        {"COD_ARTICU": "1000143", "N_PARTIDA": "97899", "COD_DEPOSI": " 3", "CANTIDAD": 400, "CANT_DESPA": 0, "COSTO_EX": 0, "ID_STA08": 1},
        {"COD_ARTICU": "1000143", "N_PARTIDA": "99999", "COD_DEPOSI": " 1", "CANTIDAD": 3, "CANT_DESPA": 0, "COSTO_EX": 0, "ID_STA08": 2},
        {"COD_ARTICU": "EQUIPO", "N_PARTIDA": "50001", "COD_DEPOSI": " 1", "CANTIDAD": 2, "CANT_DESPA": 2, "COSTO_EX": 0, "ID_STA08": 3},
        {"COD_ARTICU": "SINREF", "N_PARTIDA": "99999", "COD_DEPOSI": " 1", "CANTIDAD": 5, "CANT_DESPA": 0, "COSTO_EX": None, "ID_STA08": 2},
        {"COD_ARTICU": "TANGOC", "N_PARTIDA": "AJV1", "COD_DEPOSI": " 1", "CANTIDAD": 4, "CANT_DESPA": 0, "COSTO_EX": 12.5, "ID_STA08": 4},
        {"COD_ARTICU": "NEG", "N_PARTIDA": "99999", "COD_DEPOSI": " 1", "CANTIDAD": -2, "CANT_DESPA": 0, "COSTO_EX": 0, "ID_STA08": 2},
        {"COD_ARTICU": "INSUMOS", "N_PARTIDA": "99999", "COD_DEPOSI": " 1", "CANTIDAD": 100, "CANT_DESPA": 0, "COSTO_EX": 0, "ID_STA08": 2},
        {"COD_ARTICU": "LIBRA", "N_PARTIDA": "97899", "COD_DEPOSI": " 1", "CANTIDAD": 49.8951607, "CANT_DESPA": 49.8951607, "COSTO_EX": 0, "ID_STA08": 1},
    ],
    "articulos": [{"COD_ARTICU": "1000143", "DESCRIPCIO": "METCO 1000143"}, {"COD_ARTICU": "EQUIPO", "DESCRIPCIO": "FLEXI ARC 200"}],
    "sin_partidas": [
        {"COD_ARTICU": "VIEJO", "COD_DEPOSI": " 1", "CANT_STOCK": 7},
        {"COD_ARTICU": "VIEJO2", "COD_DEPOSI": " 1", "CANT_STOCK": -3},
        {"COD_ARTICU": "1000143", "COD_DEPOSI": " 1", "CANT_STOCK": 603},      # lleva partidas: ya esta en el detalle
        {"COD_ARTICU": "OTRO", "COD_DEPOSI": " 2", "CANT_STOCK": 9},           # otro deposito
    ],
}


class Calculo(unittest.TestCase):
    def setUp(self):
        self.r = valorizacion.calcular(DATOS)
        self.por = {(f["codigo"], f["partida"]): f for f in self.r["filas"]}

    def test_costo_de_la_carpeta_con_gastos(self):
        f = self.por[("1000143", "97899")]
        self.assertEqual(f["origen"], "carpeta")
        self.assertAlmostEqual(f["costo"], 9.095)            # 9.090 / 1000 + USD 5 / 1000 despachados
        self.assertAlmostEqual(f["valor"], 5457)
        self.assertEqual(f["carpeta"], "979")
        self.assertEqual(f["anio"], "2026")

    def test_factura_en_pesos_y_para_verificar(self):
        f = self.por[("EQUIPO", "50001")]
        self.assertAlmostEqual(f["costo"], 3000)
        self.assertTrue(f["verificar"])
        self.assertFalse(self.por[("1000143", "97899")]["verificar"])

    def test_unidad_de_compra_distinta(self):
        f = self.por[("LIBRA", "97899")]
        self.assertAlmostEqual(f["costo"], 3770.8 / (110 * 0.45359237), places=3)
        self.assertAlmostEqual(f["valor"], 3770.8, places=1)

    def test_sin_carpeta(self):
        self.assertEqual(self.por[("TANGOC", "AJV1")]["origen"], "tango")
        self.assertAlmostEqual(self.por[("TANGOC", "AJV1")]["valor"], 50)
        f = self.por[("1000143", "99999")]                    # la importacion mas nueva: 979, no 862
        self.assertEqual((f["origen"], f["costo"], f["referencia"]), ("ultima", 9.09, "979"))
        f = self.por[("SINREF", "99999")]
        self.assertEqual(f["origen"], "sin")
        self.assertIsNone(f["valor"])

    def test_fuera_del_total(self):
        codigos = {f["codigo"] for f in self.r["filas"]}
        self.assertNotIn("INSUMOS", codigos)
        self.assertNotIn("NEG", codigos)
        self.assertEqual([f["codigo"] for f in self.r["negativos"]], ["NEG"])
        self.assertEqual(len([f for f in self.r["filas"] if f["codigo"] == "1000143"]), 2)    # el deposito 3 no
        self.assertEqual([f["codigo"] for f in self.r["sin_partidas"]], ["VIEJO", "VIEJO2"])

    def test_resumen(self):
        res = self.r["resumen"]
        self.assertAlmostEqual(res["total"], 5457 + 27.27 + 6000 + 50 + 3770.8, places=1)
        self.assertEqual(res["renglones"], 6)
        self.assertEqual(res["por_origen"]["sin"], {"renglones": 1, "valor": 0})
        self.assertEqual(res["por_origen"]["carpeta"]["renglones"], 3)
        self.assertEqual([a["anio"] for a in res["por_anio"]], ["2016", "2019", "2026"])
        self.assertEqual(res["verificar"]["renglones"], 1)
        self.assertEqual(res["negativos"]["renglones"], 1)
        self.assertEqual(self.r["filas"][0]["codigo"], "EQUIPO")      # del mas caro al mas barato

    def test_estimado_con_el_coeficiente(self):
        # la carpeta 979 tiene coeficiente en Costos (1,5; sin flete doble 1,4); la 862 no: va el tipico
        cargados = {"coef_carpeta": {C979: (1.5, 1.4)}, "coef_tipico": (1.3, 1.25)}
        r = valorizacion.calcular(DATOS, cargados)
        por = {(f["codigo"], f["partida"]): f for f in r["filas"]}
        f = por[("1000143", "97899")]                         # tiene gastos en Tango: su carpeta, tal cual
        self.assertEqual((f["origen"], f["costo"]), ("carpeta", 9.095))
        f = por[("1000143", "99999")]                         # sin carpeta: ultima importacion (979) x 1,5
        self.assertEqual(f["origen"], "estimado")
        self.assertAlmostEqual(f["costo"], 9.09 * 1.5)
        self.assertAlmostEqual(f["costo_real"], 9.09 * 1.4)
        self.assertIn("1,50", f["referencia"])
        f = por[("EQUIPO", "50001")]                          # carpeta 862 sin coeficiente: el tipico
        self.assertAlmostEqual(f["costo"], 3000 * 1.3)
        self.assertIn("típico", f["referencia"])
        self.assertEqual(por[("TANGOC", "AJV1")]["origen"], "tango")
        self.assertEqual(por[("SINREF", "99999")]["origen"], "sin")
        res = r["resumen"]
        self.assertEqual(res["coeficiente_tipico"], 1.3)
        # por partida: el criterio anterior, sin estimar
        self.assertAlmostEqual(res["alternativas"]["por_partida"]["total"], 5457 + 27.27 + 6000 + 50 + 3770.8, places=1)
        self.assertLess(res["alternativas"]["sin_doble"]["diferencia"], 0)
        self.assertGreater(res["total"], res["alternativas"]["por_partida"]["total"])

    def test_con_inventario_fisico(self):
        fisico = {"nombre": "Inv", "cargado": "2026-12-02T10:00:00", "obsoletos": ["LIBRA"],
                  "articulos": {"1000143": {"cantidad": 400, "hoja": "Inv. Polvo", "descripcion": "METCO"},
                                "TANGOC": {"cantidad": 6, "hoja": "Inv. Repuesto", "descripcion": ""},
                                "NUEVO": {"cantidad": 5, "hoja": "Inv. Repuesto", "descripcion": "Solo en el inventario"}}}
        r = valorizacion.calcular(DATOS, None, fisico)
        por = {(f["codigo"], f["partida"]): f for f in r["filas"]}
        # 1000143: Tango 600 (2026) + 3 (2019); contado 400 -> va a la partida mas nueva
        f = por[("1000143", "97899")]
        self.assertEqual((f["cantidad"], f["cantidad_tango"]), (400, 600))
        self.assertAlmostEqual(f["valor"], 400 * 9.095)
        self.assertNotIn(("1000143", "99999"), por)
        no = {(f["codigo"], f["partida"]): f["cantidad"] for f in r["no_en_deposito"]}
        self.assertEqual(no, {("1000143", "97899"): 200, ("1000143", "99999"): 3})
        # TANGOC: Tango 4, contado 6 -> 2 de mas, al mismo costo
        mas = [f for f in r["filas"] if f.get("sobrante")]
        self.assertEqual({(f["codigo"], f["cantidad"]) for f in mas}, {("TANGOC", 2), ("NUEVO", 5)})
        self.assertAlmostEqual(next(f for f in mas if f["codigo"] == "TANGOC")["valor"], 25)
        # lo que el inventario no lista: aparte; LIBRA esta en Obsoletos
        nf = {f["codigo"]: f for f in r["no_figura"]}
        self.assertEqual(set(nf), {"EQUIPO", "SINREF", "LIBRA"})
        self.assertEqual(nf["LIBRA"]["en_inventario"], "Obsoletos")
        res = r["resumen"]
        self.assertAlmostEqual(res["total"], 400 * 9.095 + 6 * 12.5, places=1)
        self.assertEqual(res["fisico"]["no_en_deposito"]["articulos"], 1)
        self.assertAlmostEqual(res["fisico"]["no_figura"]["valor"], 6000 + 3770.8, places=1)
        contenido = valorizacion.excel(r, "2026-12-02 10:00")
        with zipfile.ZipFile(io.BytesIO(contenido)) as z:
            self.assertIn("No está en el depósito", z.read("xl/workbook.xml").decode())

    def test_inventario_fisico_desde_el_excel(self):
        from herramienta_tango import xlsx
        n, t = "numero", "texto"
        libro = xlsx.escribir_libro([
            ("Inv. Polvo", [("Tipo", t), ("Cantidad", n), ("Unidad", t), ("SAP", t), ("Descripcion", t)],
             [["Polvo", 50, "Lbs", "1000125", "METCO 130"], ["Polvo", 10, "Lbs", "01000125", "METCO 130 (otra fila)"],
              ["Polvo", 0, "Lbs", "1000023", "METCO 16C"]]),
            ("Inv. Repuesto", [("Tipo", t), ("Cantidad", n), ("SAP", t), ("Descripcion", t)],
             [["Repuesto", 6, "0039812", "BELT"]])])
        f = valorizacion.fisico_desde_excel(libro, "Inventario.xlsx", "x")
        a = f["articulos"]
        self.assertAlmostEqual(a["1000125"]["cantidad"], 60 * 0.45359237, places=3)     # libras a kilos, sumadas
        self.assertEqual(a["1000023"]["cantidad"], 0)
        self.assertEqual(a["39812"]["cantidad"], 6)

    def test_una_sola_fila_llega_como_objeto(self):
        d = dict(DATOS, saldos=DATOS["saldos"][0], sin_partidas=None)
        self.assertEqual(len(valorizacion.calcular(d)["filas"]), 1)

    def test_excel(self):
        contenido = valorizacion.excel(self.r, "2026-11-23 10:00")
        with zipfile.ZipFile(io.BytesIO(contenido)) as z:
            libro = z.read("xl/workbook.xml").decode()
        for hoja in ("Resumen", "Detalle", "Para verificar", "Sin costo", "Saldos negativos", "Sin partidas"):
            self.assertIn(hoja, libro)


class Base(unittest.TestCase):
    def test_lee_de_la_base_solo_con_select(self):
        base_tango._cache.clear()
        b = BaseFalsa([("FROM STA10", DATOS["saldos"]), ("FROM STA08", DATOS["partidas"]), ("FROM CPA66", DATOS["renglones"]),
                       ("FROM CPA71", DATOS["gastos"]), ("FROM CPA74", DATOS["distribucion"]), ("FROM STA11", DATOS["articulos"]),
                       ("FROM STA19", DATOS["sin_partidas"])])
        with mock.patch.object(base_tango.sys, "platform", "win32"), \
             mock.patch.object(base_tango, "es_servidor", return_value=True), \
             b.parche():
            r = base_tango.valorizacion_datos()
            base_tango.valorizacion_datos()                     # segunda vez: de la cache
            base_tango.responder_remoto("valorizacion", {})
        n = len(b.sqls)
        self.assertEqual(len(set(b.sqls)), n)                     # una sola vuelta: lo demas sale de la cache
        script = b.todo
        self.assertIn("FROM STA10", script)
        for palabra in ("INSERT", "UPDATE ", "DELETE", "DROP", "EXEC"):
            self.assertNotIn(palabra, script.upper())
        self.assertIn("calculado", r)
        self.assertGreater(r["resumen"]["total"], 0)


if __name__ == "__main__":
    unittest.main()
