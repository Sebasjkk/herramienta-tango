"""Modificar articulos (se manda la ficha entera con solo lo cambiado) y alta copiando la configuracion
de un articulo modelo (sin precios, proveedores ni los ID de la unidad de compra)."""

import tempfile
import unittest
from pathlib import Path

from herramienta_tango import edicion_articulos as ea
from herramienta_tango.edicion_articulos import EditorArticulos
from herramienta_tango.precios import PedidoInvalido, RegistroCambios
from herramienta_tango.tango import TangoError

FICHA = {"ID_STA11": 50, "COD_STA11": "METCO 8230", "DESCRIPCIO": "Polvo Metco", "DESC_ADIC": None,
         "SINONIMO": "", "COD_BARRA": None, "STOCK_MINI": 0.0, "STOCK_MAXI": 0.0, "PTO_PEDIDO": 0.0,
         "OBSERVACIONES": None, "ID_GVA125": 3, "ID_CPA14_COD_IVA_CO": 7, "PERFIL": "A",
         "GVA17": [{"precio": 1}], "CPA15": [{"prov": 1}], "COD_DESCRIP": "x",
         "STA_ARTICULO_UNIDAD_COMPRA": [{"ID_STA_ARTICULO_UNIDAD_COMPRA": 9, "ID_STA11": 50, "UNIDAD": "KG"}]}


class Tango:
    def __init__(self, ignorar=False, rechazar=False):
        self.ficha, self.enviados, self.creados = dict(FICHA), [], []
        self.ignorar, self.rechazar = ignorar, rechazar

    def listar(self, proceso, vista=""):
        return [{"ID_STA11": 50, "COD_STA11": "METCO 8230     "}, {"ID_STA11": 50, "COD_STA11": "USADO"}, {"ID_STA11": 51, "COD_STA11": "03000200"}]

    def obtener(self, proceso, id_):
        return dict(self.ficha) if id_ == 50 else None

    def actualizar(self, proceso, registro):
        if self.rechazar:
            raise TangoError("no")
        self.enviados.append(registro)
        if not self.ignorar:
            self.ficha = dict(registro)

    def crear(self, proceso, registro):
        if self.rechazar:
            raise TangoError("El campo ID_CPA14_COD_IVA_CO es requerido")
        self.creados.append(registro)
        return 4321


class Servicio:
    def olvidar(self, clave):
        pass


class TestEdicionArticulos(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = RegistroCambios(Path(self.tmp.name) / "a.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def editor(self, t=None):
        return EditorArticulos(t or Tango(), Servicio(), self.reg)

    def test_campos(self):
        c = self.editor().campos(50)
        self.assertEqual(c["codigo"], "METCO 8230")
        self.assertEqual([x["campo"] for x in c["campos"]], [k for k, *_ in ea.CAMPOS])
        self.assertEqual({x["campo"]: x["valor"] for x in c["campos"]}["DESC_ADIC"], "")
        with self.assertRaises(PedidoInvalido):
            self.editor().campos(99)

    def test_modifica_y_manda_la_ficha_entera(self):
        t = Tango()
        r = self.editor(t).modificar(50, {"DESC_ADIC": " fino ", "STOCK_MINI": "2,5", "DESCRIPCIO": "Polvo Metco"}, "yo")
        self.assertEqual(r["cambiados"], ["Descripción adicional", "Stock mínimo"])
        self.assertEqual(t.enviados[0], {**FICHA, "DESC_ADIC": "fino", "STOCK_MINI": 2.5})

    def test_sin_cambios_y_vaciar(self):
        t = Tango()
        self.assertTrue(self.editor(t).modificar(50, {"SINONIMO": ""}, "yo")["sin_cambios"])
        self.assertEqual(t.enviados, [])
        t.ficha["SINONIMO"] = "ABC"
        self.editor(t).modificar(50, {"SINONIMO": ""}, "yo")
        self.assertIsNone(t.enviados[0]["SINONIMO"])                       # vacio se manda como null

    def test_rechazos(self):
        e = self.editor()
        for cambios in ({"PERFIL": "V"}, {"DESCRIPCIO": " "}, {"DESC_ADIC": "x" * 21}, {"STOCK_MINI": "-1"},
                        {"PTO_PEDIDO": "abc"}, {}, None):
            with self.assertRaises(PedidoInvalido, msg=str(cambios)):
                e.modificar(50, cambios, "yo")

    def test_tango_no_guardo(self):
        with self.assertRaisesRegex(TangoError, "no guardó: Sinónimo"):
            self.editor(Tango(ignorar=True)).modificar(50, {"SINONIMO": "otro"}, "yo")
        with self.assertRaises(TangoError):
            self.editor(Tango(rechazar=True)).modificar(50, {"SINONIMO": "otro"}, "yo")

    # ------------------------------------------------------------ alta
    def test_plantilla_alta(self):
        p = {c["campo"]: c for c in self.editor().plantilla_alta(50)["campos"]}
        self.assertEqual(list(p)[:2], ["COD_STA11", "MODELO"])
        self.assertEqual(p["MODELO"]["valor"], "METCO 8230")
        self.assertTrue(p["DESCRIPCIO"]["obligatorio"])
        self.assertEqual(self.editor().plantilla_alta()["modelo"], None)

    def test_crea_copiando_el_modelo(self):
        t = Tango()
        r = self.editor(t).crear({"COD_STA11": " nuevo1 ", "MODELO": "metco 8230", "DESCRIPCIO": "Nuevo", "SINONIMO": ""}, "yo")
        self.assertEqual((r["id"], r["codigo"]), (4321, "NUEVO1"))
        x = t.creados[0]
        self.assertEqual((x["COD_STA11"], x["DESCRIPCIO"], x["ID_GVA125"], x["ID_CPA14_COD_IVA_CO"], x["PERFIL"]),
                         ("NUEVO1", "Nuevo", 3, 7, "A"))
        self.assertEqual((x["GVA17"], x["CPA15"]), ([], []))                 # sin precios ni proveedores
        self.assertEqual(x["STA_ARTICULO_UNIDAD_COMPRA"],
                         [{"ID_STA_ARTICULO_UNIDAD_COMPRA": None, "ID_STA11": None, "UNIDAD": "KG"}])
        self.assertNotIn("ID_STA11", x)
        self.assertNotIn("COD_DESCRIP", x)
        self.assertIsNone(x["SINONIMO"])
        self.assertTrue(x["FECHA_ALTA"].endswith("T00:00:00"))

    def test_alta_rechazos(self):
        e = self.editor()
        base = {"COD_STA11": "NUEVO1", "MODELO": "METCO 8230", "DESCRIPCIO": "Nuevo"}
        for datos in ({**base, "COD_STA11": "usado"},        # ya existe
                      {**base, "COD_STA11": "3000200"},      # = 03000200
                      {**base, "COD_STA11": ""}, {**base, "COD_STA11": "X" * 16}, {**base, "COD_STA11": "A B"},
                      {**base, "MODELO": ""}, {**base, "MODELO": "NOEXISTE"}, {**base, "DESCRIPCIO": ""},
                      {**base, "PERFIL": "V"}, None):
            with self.assertRaises(PedidoInvalido, msg=str(datos)):
                e.crear(datos, "yo")

    def test_alta_error_de_tango(self):
        with self.assertRaisesRegex(TangoError, "no dejó crear el artículo NUEVO1.*cargado hace poco"):
            self.editor(Tango(rechazar=True)).crear({"COD_STA11": "NUEVO1", "MODELO": "METCO 8230", "DESCRIPCIO": "x"}, "yo")


if __name__ == "__main__":
    unittest.main()
