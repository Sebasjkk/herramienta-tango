"""Modificar la ficha de un cliente: se manda la ficha entera con solo los campos cambiados."""

import tempfile
import unittest
from pathlib import Path

from herramienta_tango.edicion_clientes import EditorClientes
from herramienta_tango.precios import PedidoInvalido, RegistroCambios
from herramienta_tango.tango import TangoError

FICHA = {"ID_GVA14": 660, "COD_GVA14": "SCIPIO", "RAZON_SOCI": "AMG SCIPIONI", "DOMICILIO": "Calle 1",
         "TELEFONO_1": "", "E_MAIL": None, "HABILITADO": True, "ID_GVA10": 6, "OTRO": "no se toca"}


class Tango:
    def __init__(self, ignorar=False, rechazar=False):
        self.ficha, self.enviados, self.ignorar, self.rechazar = dict(FICHA), [], ignorar, rechazar

    def obtener(self, proceso, id_):
        return dict(self.ficha) if id_ == 660 else None

    def actualizar(self, proceso, registro):
        if self.rechazar:
            raise TangoError("no")
        self.enviados.append(registro)
        if not self.ignorar:
            self.ficha = dict(registro)


class Servicio:
    def olvidar(self, clave):
        pass


class TestEdicionClientes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = RegistroCambios(Path(self.tmp.name) / "c.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_campos_solo_los_que_trae_la_ficha(self):
        c = EditorClientes(Tango(), Servicio(), self.reg).campos(660)
        self.assertEqual([x["campo"] for x in c["campos"]], ["RAZON_SOCI", "DOMICILIO", "TELEFONO_1", "E_MAIL", "HABILITADO"])

    def test_modifica_y_manda_la_ficha_entera(self):
        t = Tango()
        r = EditorClientes(t, Servicio(), self.reg).modificar(660, {"DOMICILIO": " Calle  2 ", "E_MAIL": "a@b.com", "RAZON_SOCI": "AMG SCIPIONI"}, "yo")
        self.assertEqual(r["cambiados"], ["Domicilio", "E-mail"])
        self.assertEqual(t.enviados[0], {**FICHA, "DOMICILIO": "Calle 2", "E_MAIL": "a@b.com"})

    def test_sin_cambios_no_manda_nada(self):
        t = Tango()
        self.assertTrue(EditorClientes(t, Servicio(), self.reg).modificar(660, {"DOMICILIO": "Calle 1"}, "yo")["sin_cambios"])
        self.assertEqual(t.enviados, [])

    def test_campo_no_permitido_y_vacio(self):
        e = EditorClientes(Tango(), Servicio(), self.reg)
        for cambios in ({"ID_GVA10": 3}, {"CUIT": "1"}, {"RAZON_SOCI": " "}, {"DOMICILIO": "x" * 31}):
            with self.assertRaises(PedidoInvalido):
                e.modificar(660, cambios, "yo")

    def test_tango_no_guardo(self):
        with self.assertRaisesRegex(TangoError, "no guardó: Domicilio"):
            EditorClientes(Tango(ignorar=True), Servicio(), self.reg).modificar(660, {"DOMICILIO": "Otra"}, "yo")
        with self.assertRaises(TangoError):
            EditorClientes(Tango(rechazar=True), Servicio(), self.reg).modificar(660, {"DOMICILIO": "Otra"}, "yo")
