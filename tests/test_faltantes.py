"""
Faltantes de repuestos: lectura de la hoja del Excel, registro y cruce con Tango (stock, cotizacion,
OC del pedido, carpeta de la PO y sugerencias desde pedidos).
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from herramienta_tango import faltantes
from herramienta_tango.precios import PedidoInvalido
from herramienta_tango.tango.modelos import Articulo, Cotizacion, Pedido, SaldoArticulo, SaldoPartida

HOJA = [
    ["SAP", "Descripcion", "Stock Actual", "Solicitud", "O.C. / Cotizacion", "PO", "FALTA PEDIR "],
    [1001063.0, "Amdry 1718 Powder 5lb", 0.0, "Sulzer (9,08 kg.)", 14195.0],
    [1001672.0, "9MB972 PORT POWDER No.2", 0.0, "Sulzer (1)", 14374.0, 980.0],
    [],
    [1001448.0, "COMPLETE UNIT 7GH REGULATOR", 0.0, "Tecspray (1)", "BA3199"],
    [],
    [1001825.0, "DJ2701 AIR CAP", 2.0, "Scipioni", None, 980.0],
    [1063397.0, "DUMP VALVE SERVICE KIT", 0.0],
    [],
    ["1001172", "5P515 O-RING", 0.0, "Stock Minimo: 2", None, 980.0],
]


def articulo(codigo, descripcion, partidas=False, unidad="UNI"):
    return Articulo(id=1, codigo=codigo, descripcion=descripcion, descripcion_adicional="", sinonimo="", codigo_barras="",
                    usa_partidas=partidas, lleva_stock=True, perfil="A", unidad=unidad, ncm="", stock_minimo=0.0,
                    stock_maximo=0.0, punto_pedido=0.0)


def saldo_art(codigo, saldo, deposito="CENTRAL"):
    return SaldoArticulo(id_articulo=1, codigo_articulo=codigo, descripcion="", deposito=deposito, unidad="UNI",
                         saldo=saldo, comprometido=0.0, a_recibir=0.0)


def saldo_partida(codigo, saldo, deposito="CENTRAL"):
    return SaldoPartida(id_partida=1, codigo_articulo=codigo, descripcion="", deposito=deposito, partida="P1",
                        despacho="", vencimiento=None, unidad="KG", saldo=saldo)


def pedido(id_, oc, estado=2, cliente="SULZER ARGENTINA"):
    return Pedido(id=id_, numero=f" 00000-{id_:08d}", codigo_cliente="SUL", cliente=cliente, fecha="2026-11-20", fecha_entrega=None,
                  estado=estado, orden_compra_cliente=oc, fecha_orden_compra=None, deposito="CENTRAL", lista_precios="",
                  total=0.0, leyendas=())


def cotizacion(id_, corto, estado=2):
    return Cotizacion(id=id_, talonario=1, numero="0000100003199", numero_corto=corto, fecha="2026-11-10", vigencia="2026-12-10",
                      codigo_cliente="TEC", cliente="TECSPRAY", vendedor="", estado=estado, estado_texto="Autorizada",
                      moneda="US$", perdida=False)


class ServicioFalso:
    def __init__(self):
        self._articulos = [articulo("01001063", "AMDRY 1718", partidas=True, unidad="KG"), articulo("01001672", "PORT POWDER"),
                           articulo("01001448", "7GH REGULATOR"), articulo("01001825", "AIR CAP"), articulo("01001172", "O-RING"),
                           articulo("01099999", "OTRO")]
        self._partidas = [saldo_partida("01001063", 4.0), saldo_partida("01001063", 50.0, deposito="TALLER")]
        self._saldos = [saldo_art("01001063", 99.0), saldo_art("01001825", 2.0), saldo_art("01001172", 1.0), saldo_art("01099999", 1.0)]
        self._pedidos = [pedido(7, "14195"), pedido(8, "OC-77", cliente="ORTIZ")]
        self._cot = [cotizacion(31, "BA3199")]
        self._avance = [{"id": 7, "renglones": [{"codigo": "01001063", "descripcion": "AMDRY", "cantidad": 9.08, "entregado": 0, "falta": 9.08}]},
                        {"id": 8, "renglones": [{"codigo": "01099999", "descripcion": "OTRO", "cantidad": 3, "entregado": 0, "falta": 3.0},
                                                {"codigo": "01001825", "descripcion": "AIR CAP", "cantidad": 1, "entregado": 0, "falta": 1.0}]}]

    def articulos(self, forzar=False): return self._articulos, 0
    def saldos_por_partida(self, forzar=False): return self._partidas, 0
    def saldos_por_articulo(self, forzar=False): return self._saldos, 0
    def pedidos(self, forzar=False): return self._pedidos, 0
    def cotizaciones(self, forzar=False): return self._cot, 0
    def avance_pedidos(self, forzar=False): return self._avance, 0


IMPORTACIONES = {
    "carpetas": [{"id": "00000980", "corto": "980", "estado": "V", "estado_texto": "Vigente", "cerrada": False, "proveedor": "OERLIKON",
                  "fecha": "2026-11-01", "renglones": [{"codigo": "01001672", "pedido": 1.0, "equivalencia": 1.0, "falta_stock": 1.0}]}],
    "articulos": {"01001672": {"en_camino": 1.0, "carpetas_en_camino": [{"corto": "980"}]},
                  "01001448": {"en_camino": 2.0, "carpetas_en_camino": [{"corto": "979"}]}},
}


class TestExcel(unittest.TestCase):
    def test_solicitud(self):
        self.assertEqual(faltantes.leer_solicitud("Sulzer (9,08 kg.)"), {"motivo": "cliente", "cliente": "Sulzer", "cantidad": 9.08, "unidad": "kg"})
        self.assertEqual(faltantes.leer_solicitud("Sidersa (2 un.)")["cantidad"], 2.0)
        self.assertEqual(faltantes.leer_solicitud("Sidersa (2 un.)")["unidad"], "")
        self.assertEqual(faltantes.leer_solicitud("Stock Minimo: 2"), {"motivo": "stock_minimo", "cliente": "", "cantidad": 2.0, "unidad": ""})
        self.assertEqual(faltantes.leer_solicitud("Scipioni")["cliente"], "Scipioni")

    def test_hoja(self):
        rs = faltantes.desde_excel({"Inv. Repuesto": [], "Faltantes Repuestos": HOJA})
        self.assertEqual([r["codigo"] for r in rs], ["1001063", "1001672", "1001448", "1001825", "1063397", "1001172"])
        self.assertEqual((rs[0]["referencia"], rs[0]["po"], rs[1]["po"]), ("14195", "", "980"))
        # sin solicitud: es del pedido del renglon de arriba (mismo bloque)
        self.assertEqual((rs[4]["cliente"], rs[4]["referencia"]), ("Scipioni", ""))
        self.assertEqual(rs[5]["motivo"], "stock_minimo")

    def test_sin_hoja(self):
        with self.assertRaises(PedidoInvalido):
            faltantes.desde_excel({"Inv. Repuesto": []})


class TestRegistro(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = faltantes.Faltantes(Path(self.tmp.name) / "faltantes.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_alta_cambio_cierre_y_borrado(self):
        r = self.reg.guardar({"codigo": " 1001063 ", "cliente": "Sulzer", "cantidad": "9,08", "referencia": "14195"}, "Ana")
        self.assertEqual((r["id"], r["cantidad"], r["cerrado"], r["quien"]), (1, 9.08, False, "Ana"))
        r = self.reg.guardar({"id": 1, "codigo": "1001063", "cliente": "Sulzer", "cantidad": 10, "referencia": "14195", "po": "980"}, "Ana")
        self.assertEqual((r["po"], r["antes"]["po"]), ("980", ""))
        self.assertTrue(self.reg.cerrar(1, True, "Ana", "entregado")["cerrado"])
        self.assertFalse(self.reg.cerrar(1, False, "Ana")["cerrado"])
        self.reg.borrar(1)
        self.assertEqual(self.reg.todos(), [])

    def test_validacion(self):
        with self.assertRaises(PedidoInvalido):
            self.reg.guardar({"codigo": ""}, "Ana")
        with self.assertRaises(PedidoInvalido):
            self.reg.guardar({"codigo": "1", "cantidad": "mucho"}, "Ana")
        with self.assertRaises(PedidoInvalido):
            self.reg.guardar({"codigo": "1", "motivo": "stock_minimo"}, "Ana")

    def test_importar_no_repite(self):
        filas = faltantes.desde_excel({"Faltantes Repuestos": HOJA})
        r = self.reg.importar(filas, "Ana")
        self.assertEqual((r["nuevos"], r["repetidos"]), (6, 0))
        r = self.reg.importar(filas, "Ana")
        self.assertEqual((r["nuevos"], r["repetidos"]), (0, 6))


class TestVista(unittest.TestCase):
    def armar(self, renglones):
        with mock.patch.object(faltantes, "_importaciones", lambda avisos: IMPORTACIONES):
            return faltantes.vista(ServicioFalso(), renglones)

    def test_cruce(self):
        filas = faltantes.desde_excel({"Faltantes Repuestos": HOJA})
        renglones = [{"id": i + 1, **x, "cerrado": False} for i, x in enumerate(filas)]
        v = self.armar(renglones)
        por = {r["codigo"]: r for r in v["renglones"]}
        amdry = por["1001063"]
        # stock de Central por partida (el otro deposito no cuenta); el saldo por articulo no se suma a uno con partidas
        self.assertEqual(amdry["stock"], 4.0)
        self.assertEqual(amdry["referencia_tango"]["tipo"], "pedido")
        self.assertEqual((amdry["referencia_tango"]["numero"], amdry["referencia_tango"]["falta"]), ("7", 9.08))
        self.assertEqual(amdry["estado"], "falta_pedir")
        port = por["1001672"]
        self.assertEqual((port["compra"]["carpeta"], port["compra"]["falta"], port["estado"]), ("980", 1.0, "en_camino"))
        regulador = por["1001448"]
        self.assertEqual((regulador["referencia_tango"]["tipo"], regulador["referencia_tango"]["numero"]), ("cotizacion", "BA3199"))
        self.assertEqual(regulador["estado"], "en_camino")          # sin PO pero viene en la carpeta 979
        self.assertEqual(por["1001825"]["estado"], "hay_stock")     # sin cantidad y con stock
        self.assertEqual(por["1001172"]["estado"], "en_camino")     # minimo 2, hay 1, con PO
        self.assertEqual(por["1063397"]["estado"], "falta_pedir")   # no existe en Tango: stock 0
        self.assertEqual(v["avisos"], [])

    def test_sugeridos_desde_pedidos(self):
        v = self.armar([{"id": 1, "codigo": "1001063", "descripcion": "", "motivo": "cliente", "cliente": "Sulzer",
                         "cantidad": 9.08, "unidad": "", "referencia": "14195", "po": "", "nota": "", "cerrado": False}])
        # el del pedido 7 ya esta en la lista; del pedido 8, OTRO (falta 3, hay 1) se sugiere y AIR CAP (falta 1, hay 2) no
        self.assertEqual([(s["codigo"], s["pedido"]["numero"], s["referencia"]) for s in v["sugeridos"]], [("01099999", "8", "OC-77")])

    def test_sin_stock_no_inventa(self):
        class SinStock(ServicioFalso):
            def saldos_por_partida(self, forzar=False):
                raise RuntimeError("Tango no responde")
        with mock.patch.object(faltantes, "_importaciones", lambda avisos: {}):
            v = faltantes.vista(SinStock(), [{"id": 1, "codigo": "1001063", "motivo": "cliente", "cantidad": 1, "referencia": "", "po": "", "cerrado": False}])
        self.assertIsNone(v["renglones"][0]["stock"])
        self.assertEqual(v["renglones"][0]["estado"], "falta_pedir")
        self.assertTrue(v["avisos"])


if __name__ == "__main__":
    unittest.main()
