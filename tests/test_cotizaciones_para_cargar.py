"""Cotizaciones armadas en la Herramienta para que alguien las cargue en Tango (la API no deja crearlas)."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from herramienta_tango.cotizaciones_para_cargar import CotizacionesParaCargar, RegistroParaCargar
from herramienta_tango.precios import PedidoInvalido
from herramienta_tango.tango import TangoError


class Servicio:
    def __init__(self, caido=False):
        self.caido = caido

    def clientes(self):
        if self.caido:
            raise TangoError("sin conexión")
        return [NS(codigo="SCIPIO", razon_social="AMG SCIPIONI")], 0

    def articulos(self):
        if self.caido:
            raise TangoError("sin conexión")
        return [NS(codigo="0039812", descripcion="BELT 1250X50")], 0


DATOS = {"cliente": {"codigo": "scipio", "nombre": "lo que sea"}, "moneda": "US$", "vigencia": "2026-12-23",
         "notas": "  Entrega 15 días ",
         "renglones": [{"codigo": "0039812", "cantidad": "10", "precio": "241,78"},
                       {"codigo": "", "descripcion": "Servicio de armado", "cantidad": 2.5, "precio": 100, "bonificacion": "10"}]}


class TestParaCargar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ruta = Path(self.tmp.name) / "pc.json"

    def tearDown(self):
        self.tmp.cleanup()

    def pc(self, servicio=None):
        return CotizacionesParaCargar(servicio or Servicio(), RegistroParaCargar(self.ruta))

    def test_guarda_con_importes_y_datos_de_tango(self):
        c = self.pc().guardar(None, DATOS, "Usuario (10.0.0.2)")
        self.assertEqual((c["id"], c["estado"], c["creada_por"]), (1, "para_cargar", "Usuario (10.0.0.2)"))
        self.assertEqual(c["cliente"], {"codigo": "SCIPIO", "nombre": "AMG SCIPIONI"})      # nombre de Tango
        self.assertEqual(c["renglones"][0]["descripcion"], "BELT 1250X50")
        self.assertEqual([r["importe"] for r in c["renglones"]], [2417.8, 225.0])
        self.assertEqual((c["total"], c["notas"], c["moneda"]), (2642.8, "Entrega 15 días", "US$"))
        self.assertEqual(self.pc().todas()[0]["id"], 1)                                     # quedo en el archivo

    def test_cliente_nuevo_y_sin_tango(self):
        c = self.pc().guardar(None, {**DATOS, "cliente": {"nombre": " Taller  Nuevo "}}, "yo")
        self.assertEqual(c["cliente"], {"codigo": "", "nombre": "Taller Nuevo"})
        c = self.pc(Servicio(caido=True)).guardar(None, DATOS, "yo")                       # sin Tango igual se guarda
        self.assertEqual((c["id"], c["cliente"]["codigo"]), (2, "SCIPIO"))

    def test_rechazos(self):
        pc = self.pc()
        r0 = DATOS["renglones"][0]
        for datos in ({**DATOS, "cliente": {}}, {**DATOS, "cliente": {"codigo": "NOEXISTE"}}, {**DATOS, "moneda": "EUR"},
                      {**DATOS, "vigencia": "23/12/2026"}, {**DATOS, "renglones": []},
                      {**DATOS, "renglones": [{**r0, "codigo": "NOEXISTE"}]}, {**DATOS, "renglones": [{"cantidad": 1}]},
                      {**DATOS, "renglones": [{**r0, "cantidad": 0}]}, {**DATOS, "renglones": [{**r0, "precio": "-1"}]},
                      {**DATOS, "renglones": [{**r0, "bonificacion": 120}]}, {**DATOS, "renglones": [{**r0, "precio": "abc"}]},
                      {**DATOS, "renglones": [r0] * 61}, None):
            with self.assertRaises(PedidoInvalido, msg=str(datos)[:80]):
                pc.guardar(None, datos, "yo")
        self.assertEqual(pc.todas(), [])

    def test_editar_cargar_reabrir_borrar(self):
        pc = self.pc()
        c = pc.guardar(None, DATOS, "Usuario")
        c = pc.guardar(c["id"], {**DATOS, "renglones": [{**DATOS["renglones"][0], "cantidad": 12}]}, "Usuario")
        self.assertEqual((c["total"], c["modificada_por"], c["creada_por"]), (2901.36, "Usuario", "Usuario"))
        c = pc.marcar_cargada(c["id"], "ba9999", 77, "Gus")
        self.assertEqual((c["estado"], c["numero_tango"], c["id_tango"], c["cargada_por"]), ("cargada", "BA9999", 77, "Gus"))
        with self.assertRaises(PedidoInvalido):
            pc.guardar(c["id"], DATOS, "Usuario")                      # ya cargada: no se edita
        with self.assertRaises(PedidoInvalido):
            pc.marcar_cargada(c["id"], "", None, "Gus")
        c = pc.reabrir(c["id"], "Gus")
        self.assertEqual(c["estado"], "para_cargar")
        self.assertNotIn("numero_tango", c)
        pc.borrar(c["id"], "Gus")
        self.assertEqual(pc.todas(), [])
        for f in (lambda: pc.borrar(1, "x"), lambda: pc.marcar_cargada(1, "", None, "x"), lambda: pc.guardar(1, DATOS, "x")):
            with self.assertRaises(PedidoInvalido):
                f()

    def test_numero_tango_invalido(self):
        pc = self.pc()
        c = pc.guardar(None, DATOS, "Usuario")
        with self.assertRaises(PedidoInvalido):
            pc.marcar_cargada(c["id"], "<script>", None, "Gus")


if __name__ == "__main__":
    unittest.main()
