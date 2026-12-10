"""Costo de ingreso por carpeta: precio + flete + derechos + gastos del despacho."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from herramienta_tango import costos, valorizacion, xlsx
from herramienta_tango.precios import PedidoInvalido


def _carpeta_949(**extra):
    """Carpeta 949 (folio 770 de la planilla), dos productos."""
    d = {"carpeta": "0000100000949", "carpeta_corto": "949", "referencia": "Folio 770", "fecha": "2025-02-06", "completo": True,
         "cotizacion": 1054.5, "flete_seguro": 301.2, "tasa_estadistica": 3,
         "gastos": [{"concepto": "Danzas", "importe": 515.8, "moneda": "USD"},
                    {"concepto": "ANA", "importe": 10, "moneda": "USD"},
                    {"concepto": "Despacho y gastos", "importe": 649_687.2, "moneda": "$"}],
         "renglones": [{"codigo": "1000092", "descripcion": "HOSE BLOCK", "cantidad": 1, "precio": 124.79, "derechos": 12.6},
                       {"codigo": "1069187", "descripcion": "16E-P GUN", "cantidad": 2, "precio": 5258.31, "derechos": 12.6}]}
    d.update(extra)
    return d


class TestCalculo(unittest.TestCase):
    def test_formula(self):
        c = costos.calcular(costos.limpiar(_carpeta_949()))
        fob = 124.79 + 2 * 5258.31
        self.assertAlmostEqual(c["fob"], fob, places=2)
        gastos = 515.8 + 10 + 649_687.2 / 1054.5
        self.assertAlmostEqual(c["gastos"], gastos, places=2)
        r = c["renglones"][0]
        parte = 124.79 / fob
        cif = 124.79 + 301.2 * parte
        # El costo que vale es el de la planilla: precio x CIF/FOB x (1 + derechos + tasa) x (CIF + gastos)/FOB
        planilla = 124.79 * (fob + 301.2) / fob * 1.156 * (fob + 301.2 + gastos) / fob
        self.assertAlmostEqual(r["costo_unitario"], planilla, places=3)
        self.assertAlmostEqual(c["total"], sum(x["costo_total"] for x in c["renglones"]), places=1)
        # Sin el flete dos veces ni derechos sobre los gastos: da menos
        esperado = cif * (1 + 0.156) + gastos * parte          # derechos 12,6 % + tasa 3 % sobre el CIF
        self.assertAlmostEqual(r["costo_unitario_real"], esperado, places=3)
        self.assertLess(c["sin_doble"]["total"], c["total"])
        self.assertAlmostEqual(c["sin_doble"]["diferencia"], c["sin_doble"]["total"] - c["total"], places=1)
        self.assertEqual(c["avisos"], [])

    def test_fob_del_despacho(self):
        # Carpeta 3251061 (folio 784): el despacho declara FOB 4.034 y los productos suman 3.819,40;
        # CIF 4.447, derechos 9 %, gastos 1.000. Se reparte todo lo que se pago, ni mas ni menos.
        d = {"referencia": "Folio 784", "fob_despacho": 4034, "flete_seguro": 413, "tasa_estadistica": 3,
             "gastos": [{"concepto": "Danzas", "importe": 500, "moneda": "USD"},
                        {"concepto": "Despacho y gastos", "importe": 500, "moneda": "USD"}],
             "renglones": [{"codigo": "0039812", "cantidad": 10, "precio": 101.492, "derechos": 9},
                           {"codigo": "0039814", "cantidad": 10, "precio": 101.492, "derechos": 9},
                           {"codigo": "0039815", "cantidad": 10, "precio": 73.788, "derechos": 9},
                           {"codigo": "0039816", "cantidad": 6, "precio": 73.788, "derechos": 9},
                           {"codigo": "0039813", "cantidad": 6, "precio": 101.492, "derechos": 9}]}
        c = costos.calcular(costos.limpiar(d))
        self.assertAlmostEqual(c["cif"], 4447, places=2)
        self.assertAlmostEqual(c["ajuste_fob"], 4034 - c["fob"], places=2)
        # igual que la planilla: 169,20 y 123,01
        self.assertAlmostEqual(c["renglones"][0]["costo_unitario"], 169.20, places=2)
        self.assertAlmostEqual(c["renglones"][2]["costo_unitario"], 123.01, places=2)
        # sin el flete doble ni derechos sobre gastos: se reparte lo que se pago
        self.assertAlmostEqual(c["sin_doble"]["total"], 4447 * 1.12 + 1000, places=0)
        self.assertAlmostEqual(c["renglones"][0]["costo_unitario_real"], 101.492 * (4447 * 1.12 + 1000) / c["fob"], places=2)
        self.assertEqual(c["avisos"], [])
        # sin FOB del despacho, el de los productos (como antes)
        sin = costos.calcular(costos.limpiar({**d, "fob_despacho": None}))
        self.assertAlmostEqual(sin["cif"], c["fob"] + 413, places=2)
        # muy distinto: seguro falta un producto
        d["renglones"].pop()
        self.assertTrue(costos.calcular(costos.limpiar(d))["avisos"])

    def test_libras_a_kilos(self):
        d = _carpeta_949(renglones=[{"codigo": "1000125", "cantidad": 50, "unidad": "lb", "precio": 23.79,
                                     "equivalencia": costos.LIBRA_KG, "derechos": 12.6}])
        r = costos.calcular(costos.limpiar(d))["renglones"][0]
        self.assertEqual((r["unidad_compra"], r["unidad_stock"]), ("lb", "kg"))
        self.assertAlmostEqual(r["costo_stock"], r["costo_unitario"] * 2.205, places=3)       # como la planilla
        self.assertAlmostEqual(r["costo_stock_real"], r["costo_unitario_real"] * 2.205, places=3)

    def test_avisos(self):
        d = _carpeta_949(cotizacion=None)
        d["renglones"][0]["derechos"] = None
        c = costos.calcular(costos.limpiar(d))
        self.assertIn("Cotización", c["pendientes"])
        self.assertIn("% de derechos (1)", c["pendientes"])
        self.assertEqual(c["renglones"][0]["revisar"], "Falta el % de derechos")
        # un producto con un coeficiente muy distinto al resto (como Metco 12C: 3,10 contra 1,4)
        d = _carpeta_949()
        d["renglones"] += [{"codigo": "A", "cantidad": 1, "precio": 100, "derechos": 0},
                           {"codigo": "B", "cantidad": 1, "precio": 100, "derechos": 0, "equivalencia": 1}]
        c = costos.calcular(costos.limpiar(d))
        self.assertEqual(c["revisar"], 0)
        d["renglones"][3]["precio"] = 100 / 2.2025              # precio por lb pero cantidad en kg
        d["renglones"][3]["cantidad"] = 2.2025
        self.assertEqual(costos.calcular(costos.limpiar(d))["revisar"], 0)   # mismo FOB, mismo coeficiente

    def test_validacion(self):
        with self.assertRaises(PedidoInvalido):
            costos.limpiar(_carpeta_949(renglones=[]))
        with self.assertRaises(PedidoInvalido):
            costos.limpiar(_carpeta_949(cotizacion="mil"))
        self.assertEqual(costos.limpiar(_carpeta_949(cotizacion="1.054,50"))["cotizacion"], 1054.5)
        with self.assertRaises(PedidoInvalido):
            costos.limpiar(_carpeta_949(fecha="06/02/2025"))


class TestRegistro(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.reg = costos.Costos(Path(self.dir.name) / "costos.json")

    def test_guardar_y_vigentes(self):
        a = self.reg.guardar(_carpeta_949(), "Ana (10.0.0.1)")
        b = self.reg.guardar(_carpeta_949(carpeta="0000100000980", carpeta_corto="980", referencia="Folio 900",
                                          fecha="2026-11-01"), "Ana")
        self.assertEqual([x["id"] for x in self.reg.todos()], [b["id"], a["id"]])   # el mas nuevo primero
        v = {x["codigo"]: x for x in self.reg.vigentes()}
        self.assertEqual(v["1000092"]["carpeta_corto"], "980")
        self.assertEqual(v["1000092"]["ingresos"], 2)
        # editar
        d = self.reg.uno(a["id"]); d["cotizacion"] = 2000
        self.assertEqual(self.reg.guardar(d, "Gus")["modificado_por"], "Gus")
        self.assertEqual(self.reg.uno(a["id"])["cotizacion"], 2000)
        self.reg.borrar(b["id"])
        self.assertEqual(len(self.reg.todos()), 1)
        with self.assertRaises(PedidoInvalido):
            self.reg.uno(b["id"])
        # Excel para Usuario y del calculo
        self.assertTrue(costos.excel_vigentes(self.reg.vigentes()).startswith(b"PK"))
        self.assertTrue(costos.excel_calculo(self.reg.uno(a["id"])).startswith(b"PK"))

    def test_costo_cargado_a_mano(self):
        self.reg.guardar(_carpeta_949(), "x")                       # 1000092 sale de la carpeta 949 (2025-02-06)
        antes = {x["codigo"]: x["costo_stock"] for x in self.reg.vigentes()}["1000092"]
        # un articulo que no tiene carpeta, por libra: queda por kg (x 2,205 como la planilla)
        a = self.reg.cargar_costo({"codigo": "1000125", "descripcion": "METCO 130", "costo": "34,28", "unidad": "lb",
                                   "fecha": "2026-11-20", "carpeta": "979", "proveedor": "Oerlikon"}, "Usuario")
        self.assertAlmostEqual(a["costo_stock"], 34.28 * 2.205)
        self.assertEqual((a["unidad_stock"], a["unidad_compra"], a["antes"]), ("kg", "lb", None))
        # uno que ya tenia costo de carpeta, con el codigo con ceros adelante: el mas nuevo manda
        b = self.reg.cargar_costo({"codigo": "01000092", "costo": 200, "unidad": "un"}, "Usuario")
        self.assertEqual(b["fecha"], date.today().isoformat())
        v = {x["codigo"]: x for x in self.reg.vigentes()}
        self.assertNotIn("01000092", v)
        self.assertEqual((v["1000092"]["costo_stock"], v["1000092"]["directo"], v["1000092"]["anterior"]), (200, b["id"], antes))
        self.assertEqual(v["1000092"]["ingresos"], 2)
        self.assertEqual((v["1000125"]["referencia"], v["1000125"]["carpeta_corto"]), (costos.CARGADO_A_MANO, "979"))
        # la valorizacion lo usa
        self.assertEqual(costos.para_valorizar(self.reg.costos_por_articulo())["ultimo"]["1000092"], 200)
        # cambiarlo
        c = self.reg.cargar_costo({"id": b["id"], "codigo": "1000092", "costo": 210, "unidad": "un"}, "Gus")
        self.assertEqual((c["antes"], c["costo_stock"], c["modificado_por"]), (200, 210, "Gus"))
        self.assertEqual(len(self.reg.directos()), 2)
        # borrarlo: vuelve el de la carpeta
        self.reg.borrar_costo(b["id"])
        self.assertAlmostEqual({x["codigo"]: x["costo_stock"] for x in self.reg.vigentes()}["1000092"], antes)
        self.assertTrue(costos.excel_vigentes(self.reg.vigentes()).startswith(b"PK"))
        for malo in ({"codigo": "", "costo": 1}, {"codigo": "X", "costo": 0}, {"codigo": "X", "costo": "abc"},
                     {"codigo": "X", "costo": 1, "unidad": "m"}, {"codigo": "X", "costo": 1, "fecha": "20/11/2026"}):
            with self.assertRaises(PedidoInvalido):
                self.reg.cargar_costo(malo, "x")
        with self.assertRaises(PedidoInvalido):
            self.reg.borrar_costo(99)

    def test_parcial_hasta_que_esta_completo(self):
        """Los gastos llegan de a poco: se guarda lo que hay y no se usa como costo hasta marcarlo completo."""
        viejo = self.reg.guardar(_carpeta_949(completo=True, fecha="2024-01-01"), "x")
        d = _carpeta_949(fecha="2025-02-06", flete_seguro=None, cotizacion=None, completo=False,
                         gastos=[{"concepto": "Danzas", "importe": 515.8, "moneda": "USD"},
                                 {"concepto": "ANA", "importe": None, "moneda": "USD"},
                                 {"concepto": "Despacho y gastos", "importe": None, "moneda": "$"}])
        nuevo = self.reg.guardar(d, "x")
        self.assertFalse(nuevo["completo"])
        self.assertEqual(nuevo["calculo"]["pendientes"], ["Flete y seguro", "ANA", "Despacho y gastos", "Cotización"])
        self.assertEqual([g["concepto"] for g in nuevo["gastos"]], ["Danzas", "ANA", "Despacho y gastos"])  # los vacios quedan
        res = {x["id"]: x for x in self.reg.todos()}
        self.assertEqual((res[nuevo["id"]]["completo"], len(res[nuevo["id"]]["pendientes"])), (False, 4))
        # mientras falta, vale el costo del ingreso anterior
        self.assertEqual({v["id"] for v in self.reg.vigentes()}, {viejo["id"]})
        d = self.reg.uno(nuevo["id"])
        d.update(flete_seguro=301.2, cotizacion=1054.5, completo=True)
        d["gastos"][1]["importe"], d["gastos"][2]["importe"] = 10, 649_687.2
        r = self.reg.guardar(d, "x")
        self.assertEqual(r["calculo"]["pendientes"], [])
        self.assertEqual({v["id"] for v in self.reg.vigentes()}, {nuevo["id"]})

    def test_valorizacion_usa_el_costo_cargado(self):
        # carpeta 949 llego en dos despachos: se promedia ponderando por cantidad
        self.reg.guardar(_carpeta_949(), "x")
        self.reg.guardar(_carpeta_949(referencia="Folio 770/1", cotizacion=1061.5,
                                      renglones=[{"codigo": "1000092", "cantidad": 3, "precio": 124.79, "derechos": 12.6}]), "x")
        cargados = costos.para_valorizar(self.reg.costos_por_articulo())
        por_carpeta, ultimo = cargados["por_carpeta"], cargados["ultimo"]
        ingresos = self.reg.costos_por_articulo()["1000092"]
        esperado = sum(x["costo_stock"] * x["cantidad_stock"] for x in ingresos) / 4
        self.assertAlmostEqual(por_carpeta[("0000100000949", "1000092")], esperado, places=4)
        # coeficiente de la carpeta: costo / FOB de sus dos ingresos
        c = [self.reg.uno(i["id"])["calculo"] for i in ingresos]
        self.assertAlmostEqual(cargados["coef_carpeta"]["0000100000949"][0],
                               sum(x["total"] for x in c) / sum(x["fob"] for x in c), places=4)
        self.assertEqual(cargados["coef_tipico"], cargados["coef_carpeta"]["0000100000949"])
        self.assertLess(cargados["ultimo_real"]["1000092"], ultimo["1000092"])

        datos = {"partidas": [{"ID_STA08": 1, "N_PARTIDA": "P1", "N_DESPACHO": "D1", "ID_CARPETA": "0000100000949", "FECHA": "2025-02-06"},
                              {"ID_STA08": 2, "N_PARTIDA": "P2", "N_DESPACHO": "", "ID_CARPETA": "", "FECHA": "2020-01-01"}],
                 "saldos": [{"COD_ARTICU": "01000092", "N_PARTIDA": "P1", "COD_DEPOSI": "1", "CANTIDAD": 2, "CANT_DESPA": 4, "COSTO_EX": 0, "ID_STA08": 1},
                            {"COD_ARTICU": "01000092", "N_PARTIDA": "P2", "COD_DEPOSI": "1", "CANTIDAD": 1, "CANT_DESPA": 0, "COSTO_EX": 0, "ID_STA08": 2}],
                 "renglones": [], "gastos": [], "articulos": [], "sin_partidas": []}
        r = valorizacion.calcular(datos, cargados)
        f = {x["partida"]: x for x in r["filas"]}
        # principal: las dos partidas al ultimo costo del articulo, como la planilla de inventario
        self.assertEqual((f["P1"]["origen"], f["P2"]["origen"]), ("cargado", "cargado"))
        self.assertAlmostEqual(f["P1"]["costo"], ultimo["1000092"], places=3)
        self.assertAlmostEqual(r["resumen"]["total"], 3 * ultimo["1000092"], places=1)
        # alternativa por partida: P1 al costo de su carpeta (promedio de los dos despachos)
        self.assertEqual(f["P1"]["origen_partida"], "cargado")
        self.assertAlmostEqual(f["P1"]["costo_partida"], esperado, places=3)
        alt = r["resumen"]["alternativas"]
        self.assertAlmostEqual(alt["por_partida"]["total"], 2 * esperado + ultimo["1000092"], places=1)
        self.assertLess(alt["sin_doble"]["diferencia"], 0)
        sin = valorizacion.calcular(datos)                     # sin costos cargados, como antes
        self.assertEqual(sin["filas"][0]["origen"], "sin")


class TestPlanillaInventarios(unittest.TestCase):
    def _hojas(self):
        cab = ["Folio", "Orden", "Fecha Factura", "Fecha Imputacion", "nro Invoce", "Posicion SIM", "Compañía", "Tipo de flete", None,
               "ITEM", "QTY", "Stock N", "DESCRIPTION", "Unit Price", "Total Price", "P", "Q", "R", "S", "Derech", None,
               "FOB", "CIF", "Danzas", "ANA", "Despacho y gastos", "Total", None, "Cot USD"]
        item = [None] * 9 + ["Item", "Cant.", "SAP", "Descripción", "Unit Price", "Total Price"]
        f = lambda folio, orden, cant, sap, desc, precio, der, tot=None: (
            [folio, orden, 45678.0, 45688.0, 1.0, "3824.99", None, None, None, 1.0, cant, sap, desc, precio, None, 0, 0, 0, 0, der, None]
            + (tot or []))
        filas = [cab, item,
                 # 50 con formato «50 lb»: en el archivo es solo el numero
                 f(771.0, 950.0, 50.0, 1000125.0, "METCO 130 POWDER 5 lb", 23.79, 12.6),
                 f(771.0, 950.0, "10 kg", 1002519.0, "Metco 12C", 98.40, 5.4,
                   [3000.0, 3100.0, 50.0, 10.0, 400.0, None, None, 1048.5]),
                 [], item,
                 f("xxx", None, 1, 1.0, "copia", 1.0, 0, [1.0, 1.0, 0, 0, 0, None, None, 1000.0]),
                 [], item,
                 f(769.0, "0001-92024867", 4000.0, "lb", "Zinc 1,6 mm", 4.86, 10.8,
                   [19440.0, 19900.0, 0.0, 736.9, 2933.0, None, None, 1041.0])]
        return {"Altas 2026": filas, "resumen 2026": []}

    def test_lee_los_bloques_y_los_ata_a_tango(self):
        # en Tango la carpeta 950 tiene los polvos en kg (22,7 kg) con equivalencia 1; en la planilla, 50 lb
        carpetas = [{"id": "0000100000950", "corto": "950", "proveedor": "OERLIKON",
                     "renglones": [{"codigo": "1000125", "equivalencia": 1, "facturado": 22.68},
                                   {"codigo": "1002519", "equivalencia": 1, "facturado": 10}]}]
        b = costos.desde_planilla(self._hojas(), carpetas, ["1000125", "1002519"])
        self.assertEqual([x["referencia"] for x in b], ["Folio 771 · 950", "Folio 769 · 0001-92024867"])
        x = b[0]
        self.assertEqual((x["carpeta"], x["carpeta_corto"], x["proveedor"], x["cotizacion"]), ("0000100000950", "950", "OERLIKON", 1048.5))
        self.assertEqual(x["flete_seguro"], 100.0)
        self.assertEqual([g["importe"] for g in x["gastos"]], [50.0, 10.0, 400.0])
        r = {y["codigo"]: y for y in x["renglones"]}
        self.assertEqual((r["1000125"]["cantidad"], r["1000125"]["unidad"]), (50, "lb"))
        self.assertAlmostEqual(r["1000125"]["equivalencia"], costos.LIBRA_KG)
        self.assertEqual((r["1002519"]["cantidad"], r["1002519"]["equivalencia"]), (10, 1))   # en kg: sin pasar de lb
        self.assertEqual(x["fob_despacho"], 3000.0)          # como la planilla, aunque sea muy distinto...
        self.assertTrue(costos.calcular(costos.limpiar(x))["avisos"])   # ...avisa
        # sin codigo SAP (la unidad esta en esa columna) y sin carpeta en Tango
        z = b[1]
        self.assertEqual((z["carpeta"], z["renglones"][0]["codigo"], z["renglones"][0]["unidad"]), ("", "", "lb"))
        self.assertEqual(z["fecha"], "2025-01-31")
        c = costos.calcular(costos.limpiar(x))
        self.assertEqual(c["revisar"], 0)

    def test_numero_que_coincide_con_otra_carpeta(self):
        carpetas = [{"id": "0000100000950", "corto": "950", "renglones": [{"codigo": "9999999", "equivalencia": 1}]}]
        b = costos.desde_planilla(self._hojas(), carpetas, [])[0]
        self.assertEqual(b["carpeta"], "")
        # sin la carpeta de Tango, la libra sale de la descripcion («POWDER 5 lb»)
        self.assertEqual(b["renglones"][0]["unidad"], "lb")

    def test_importar_no_repite(self):
        with tempfile.TemporaryDirectory() as d:
            reg = costos.Costos(Path(d) / "costos.json")
            b = costos.desde_planilla(self._hojas(), [], [])
            self.assertEqual(reg.importar(b, "x")["importados"], 2)
            self.assertEqual(reg.importar(b, "x"), {"importados": 0, "actualizados": 2, "repetidos": 0, "errores": []})
            self.assertEqual(len(reg.todos()), 2)
            # lo que se modifico en la app no se pisa
            uno = reg.todos()[0]
            reg.guardar({**reg.uno(uno["id"]), "proveedor": "Otro"}, "y")
            self.assertEqual(reg.importar(b, "x"), {"importados": 0, "actualizados": 1, "repetidos": 1, "errores": []})
            self.assertEqual(reg.uno(uno["id"])["proveedor"], "Otro")

    def test_lo_guardado_antes_se_limpia(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "costos.json"
            reg = costos.Costos(ruta)
            reg.importar(costos.desde_planilla(self._hojas(), [], []), "x")
            datos = json.loads(ruta.read_text(encoding="utf-8"))
            datos[0].update(creado_por="Alguien (10.0.0.9)", nota="Importado de la planilla de Alguien. Ahí el FOB decía 1.")
            ruta.write_text(json.dumps(datos), encoding="utf-8")
            r = reg.uno(datos[0]["id"])
            self.assertEqual((r["creado_por"], r["nota"]), (costos.PLANILLA, costos.NOTA_IMPORTADO + " Ahí el FOB decía 1."))
            self.assertNotIn("Alguien", ruta.read_text(encoding="utf-8"))

    def test_da_lo_mismo_que_la_columna_s(self):
        h = self._hojas()
        u = costos.calcular(costos.limpiar(costos.desde_planilla(h, [], [])[0]))["renglones"]
        filas = h["Altas 2026"]
        filas[2][18] = u[0]["costo_unitario"] * 2.2025        # fila vieja: lb a kg con 2,2025
        filas[3][18] = u[1]["costo_unitario"] * 2.2025        # en kg, pero la planilla igual multiplico
        x = costos.desde_planilla(h, [], [])[0]
        r = costos.calcular(costos.limpiar(x))["renglones"]
        self.assertAlmostEqual(r[0]["costo_stock"], filas[2][18], places=3)
        self.assertAlmostEqual(r[1]["costo_stock"], filas[3][18], places=3)
        self.assertTrue(r[1]["revisar"])                      # coeficiente de mas: que lo revisen
        self.assertEqual(x["nota"], costos.NOTA_IMPORTADO)
        filas[2][18] = 999.0                                  # la formula apuntaba a otra carpeta
        self.assertIn("daba 999.00", costos.desde_planilla(h, [], [])[0]["nota"])

    def test_fob_del_despacho_poco_distinto_se_reparte(self):
        h = self._hojas()
        h["Altas 2026"][3][21] = 2200.0                       # productos 2.173,50: 1,2 % de cargos de la factura
        x = costos.desde_planilla(h, [], [])[0]
        self.assertEqual(x["fob_despacho"], 2200.0)
        self.assertEqual(x["nota"], costos.NOTA_IMPORTADO)
        self.assertAlmostEqual(costos.calcular(costos.limpiar(x))["cif"], 3100.0, places=2)

    def test_lo_importado_antes_toma_el_fob_de_la_nota(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "costos.json"
            reg = costos.Costos(ruta)
            reg.importar(costos.desde_planilla(self._hojas(), [], []), "x")
            datos = json.loads(ruta.read_text(encoding="utf-8"))
            for r in datos:
                r.pop("fob_despacho")
            datos[0]["nota"] = costos.NOTA_IMPORTADO + " Ahí el FOB decía 2,200.00 y los productos suman 2,173.50."
            datos[1]["nota"] = costos.NOTA_IMPORTADO + " Ahí el FOB decía 3,000.00 y los productos suman 2,173.50."
            ruta.write_text(json.dumps(datos), encoding="utf-8")
            a, b = reg.uno(datos[0]["id"]), reg.uno(datos[1]["id"])
            self.assertEqual((a["fob_despacho"], a["nota"]), (2200.0, costos.NOTA_IMPORTADO))
            self.assertEqual((b["fob_despacho"], b["nota"]), (3000.0, costos.NOTA_IMPORTADO))

    def test_planilla_sin_hoja(self):
        with self.assertRaises(PedidoInvalido):
            costos.desde_planilla({"Hoja1": []}, [], [])


if __name__ == "__main__":
    unittest.main()
