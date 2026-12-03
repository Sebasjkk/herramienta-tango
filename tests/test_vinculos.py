"""
Vinculos de remitos hechos a mano en la Herramienta: factura confirmada, pedido y "no se factura".
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from herramienta_tango.precios import PedidoInvalido
from herramienta_tango.tango.modelos import Pedido
from herramienta_tango.vinculos import Vinculos, aplicar, clave, con_remitos_vinculados


def remito(**extra):
    r = {"numero": "R0000800000140", "pedidos": [], "facturas": [], "sin_facturar": True,
         "posibles_facturas": [{"numero": "A 00003-00013006"}], "anulado": False}
    r.update(extra)
    return r


class TestVinculos(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = Vinculos(Path(self.tmp.name) / "vinculos_remitos.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_clave(self):
        self.assertEqual(clave("R0000800000140"), clave("R 00008-00000140"))
        with self.assertRaises(PedidoInvalido):
            clave("")

    def test_factura_confirmada(self):
        self.reg.factura("R0000800000140", {"numero": " A 00003-00013006 ", "t_comp": "FAC", "n_comp": "A0000300013006"}, "Ana (10.0.0.2)")
        v = Vinculos(self.reg.ruta).todos()[clave("R0000800000140")]
        self.assertEqual((v["factura"]["numero"], v["factura"]["quien"]), ("A 00003-00013006", "Ana (10.0.0.2)"))
        r = aplicar(remito(), v)
        self.assertFalse(r["sin_facturar"])
        self.assertEqual(r["facturas"][0]["numero"], "A 00003-00013006")
        self.assertTrue(r["facturas"][0]["manual"])
        self.assertEqual(r["posibles_facturas"], [])
        # quitar el vinculo borra la entrada
        self.reg.factura("R0000800000140", None, "Ana")
        self.assertEqual(self.reg.todos(), {})

    def test_no_se_factura(self):
        self.reg.no_factura("R0000800000140", "Muestra", "para prueba", "Ana")
        r = aplicar(remito(), self.reg.todos()[clave("R0000800000140")])
        self.assertFalse(r["sin_facturar"])
        self.assertEqual((r["no_factura"]["motivo"], r["no_factura"]["nota"]), ("Muestra", "para prueba"))
        with self.assertRaises(PedidoInvalido):
            self.reg.no_factura("R0000800000140", "Inventado", "", "Ana")
        self.reg.no_factura("R0000800000140", "", "", "Ana")                  # motivo vacio = quitar
        self.assertEqual(self.reg.todos(), {})

    def test_pedido(self):
        self.reg.pedido("R0000800000140", {"id": "55", "numero": "00000000002010", "orden_compra": "OC-1"}, "Ana")
        r = aplicar(remito(), self.reg.todos()[clave("R0000800000140")])
        self.assertEqual((r["pedidos"][0]["id"], r["pedidos"][0]["orden_compra"], r["pedidos"][0]["manual"]), (55, "OC-1", True))
        self.assertTrue(r["sin_facturar"])                                     # el pedido no cambia la facturacion
        with self.assertRaises(PedidoInvalido):
            self.reg.pedido("R0000800000140", {"numero": ""}, "Ana")

    def test_pedido_con_remito_vinculado_deja_de_estar_pendiente(self):
        def ped(id_, numero, estado):
            return Pedido(id=id_, numero=numero, codigo_cliente="C1", cliente="Cli", fecha=None, fecha_entrega=None, estado=estado,
                          orden_compra_cliente="", fecha_orden_compra=None, deposito="", lista_precios="", total=0, leyendas=())
        pedidos = [ped(55, "X0000100002010", 2), ped(56, "X0000100002011", 1), ped(57, "X0000100002012", 5),
                   ped(58, "X0000100002013", 1)]
        self.reg.pedido("R0000800000140", {"id": "55", "numero": "X0000100002010"}, "Ana (10.0.0.2)")
        self.reg.pedido("R0000800000141", {"numero": "X0000100002011"}, "Ana")    # sin id: por numero
        self.reg.pedido("R0000800000142", {"id": "57", "numero": "X0000100002012"}, "Ana")   # anulado: no se toca
        r = con_remitos_vinculados(pedidos, self.reg.todos())
        self.assertEqual([x.estado for x in r], [3, 3, 5, 1])
        self.assertEqual((r[0].estado_tango, r[0].remito_vinculado["remito"], r[0].remito_vinculado["quien"]),
                         (2, "R0000800000140", "Ana (10.0.0.2)"))
        self.assertIsNone(r[3].remito_vinculado)
        # quitar el vinculo lo vuelve a dejar pendiente
        self.reg.pedido("R0000800000140", None, "Ana")
        self.assertEqual(con_remitos_vinculados(pedidos, self.reg.todos())[0].estado, 2)
        self.assertIs(con_remitos_vinculados(pedidos, {}), pedidos)

    def test_lo_de_tango_manda(self):
        """Si Tango ya tiene el pedido o la factura, lo vinculado a mano no lo pisa."""
        self.reg.factura("R1", {"numero": "A 1"}, "Ana")
        self.reg.pedido("R1", {"numero": "9"}, "Ana")
        r = aplicar(remito(facturas=[{"numero": "A 2"}], sin_facturar=False, pedidos=[{"numero": "7"}]), self.reg.todos()["1"])
        self.assertEqual([f["numero"] for f in r["facturas"]], ["A 2"])
        self.assertEqual([p["numero"] for p in r["pedidos"]], ["7"])

    def test_anulado_no_cambia_la_facturacion(self):
        self.reg.no_factura("R1", "Muestra", "", "Ana")
        r = aplicar(remito(anulado=True, sin_facturar=False, facturas=None), self.reg.todos()["1"])
        self.assertNotIn("no_factura", r)

    def test_factura_vacia(self):
        with self.assertRaises(PedidoInvalido):
            self.reg.factura("R1", {"numero": "  "}, "Ana")


if __name__ == "__main__":
    unittest.main()
