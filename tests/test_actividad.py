"""
Historial de actividad: se guarda, se lee por seccion y cada accion se describe en palabras.
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from herramienta_tango import actividad
from herramienta_tango.actividad import Actividad, entrada
from herramienta_tango.precios import describir
from herramienta_tango.web.servidor import describir_accion


class TestRegistro(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = Actividad(Path(self.tmp.name) / "actividad.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_guardar_y_leer_por_seccion(self):
        self.reg.guardar(entrada("ventas", "Factura vinculada", "Remito 140", "Ana (10.0.0.2)", "/remitos?q=140"))
        self.reg.guardar(entrada("inventario", "Ajuste de stock armado", "Ajuste 3", "Juan"))
        self.reg.guardar(entrada("cualquiera", "Algo", "", "Juan"))              # seccion desconocida -> sistema
        todas = self.reg.ultimas()
        self.assertEqual([e["accion"] for e in todas], ["Algo", "Ajuste de stock armado", "Factura vinculada"])
        self.assertEqual(todas[0]["seccion"], "sistema")
        self.assertEqual([e["accion"] for e in self.reg.ultimas("ventas")], ["Factura vinculada"])
        self.assertEqual(self.reg.ultimas("ventas")[0]["enlace"], "/remitos?q=140")
        self.assertEqual(len(self.reg.ultimas(limite=2)), 2)

    def test_recibir_de_otra_pc(self):
        with mock.patch.object(actividad, "registro", return_value=self.reg):
            actividad.recibir({"fecha": "2026-12-01T10:00:00", "seccion": "precios", "accion": "Cambiar precio",
                               "detalle": "x" * 1000, "quien": "Ana"})
            with self.assertRaises(ValueError):
                actividad.recibir({"seccion": "precios"})
        e = self.reg.ultimas()[0]
        self.assertEqual((e["fecha"], e["seccion"]), ("2026-12-01T10:00:00", "precios"))
        self.assertEqual(len(e["detalle"]), actividad.MAX_TEXTO)

    def test_en_las_pruebas_no_se_anota(self):
        with mock.patch.object(actividad, "registro", return_value=self.reg):
            actividad.anotar("ventas", "No debería quedar")
        self.assertEqual(self.reg.ultimas(), [])


class TestDescripciones(unittest.TestCase):
    def test_precios(self):
        t = describir("cambiar precio", {"lista": "Mayorista", "articulo": "1000125", "antes": {"precio": 10}, "despues": {"precio": 1234.5}})
        self.assertEqual(t, "Lista Mayorista · artículo 1000125 · 10,00 → 1.234,50")
        self.assertEqual(describir("ajuste de precios", {"porcentaje": 5, "alcance": "toda la lista", "articulos": 40}),
                         "+5 % · toda la lista · 40 artículos")
        self.assertEqual(describir("eliminar pedido", {"pedido": "0000100002001"}), "pedido 100002001")

    def test_acciones_de_la_herramienta(self):
        s, a, d, enlace = describir_accion("/api/vinculos/factura", {"remito": "R0000800000140", "factura": {"numero": "A 00003-00013006"}}, {})
        self.assertEqual((s, a, d), ("ventas", "Factura vinculada a un remito", "Remito R 00008-00000140 · factura A 00003-00013006"))
        self.assertEqual(enlace, "/remitos?q=R0000800000140")
        self.assertEqual(describir_accion("/api/vinculos/no-factura", {"remito": "R0000800000140", "motivo": ""}, {})[1],
                         "Remito vuelve a «sin facturar»")
        self.assertEqual(describir_accion("/api/ajustes/crear", {}, {"id": 4, "renglones": [{}, {}], "nota": "merma"})[2],
                         "Ajuste 4 · 2 renglones · merma")
        self.assertEqual(describir_accion("/api/recuentos/estado", {}, {"id": 2, "nombre": "Dic", "estado": "cerrado"})[1], "Recuento cerrado")
        # consultas, vistas previas y cada conteo no se anotan; precios y pedidos los anota su propio registro
        for ruta in ("/api/recuentos/contar", "/api/costos/vista-previa", "/api/ajustes/inventario", "/api/precios/cambiar",
                     "/api/pedidos/cerrar", "/api/listas/importar/analizar"):
            self.assertIsNone(describir_accion(ruta, {}, {}), ruta)


if __name__ == "__main__":
    unittest.main()
