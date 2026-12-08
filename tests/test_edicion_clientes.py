"""Modificar la ficha de un cliente: se manda la ficha entera con solo los campos cambiados.
Alta de clientes: se manda lo cargado mas los valores fijos que Tango exige (api/Create)."""

import tempfile
import unittest
from pathlib import Path

from herramienta_tango import edicion_clientes as ec
from herramienta_tango.edicion_clientes import EditorClientes
from herramienta_tango.precios import PedidoInvalido, RegistroCambios
from herramienta_tango.tango import TangoError, procesos

FICHA = {"ID_GVA14": 660, "COD_GVA14": "SCIPIO", "RAZON_SOCI": "AMG SCIPIONI", "DOMICILIO": "Calle 1",
         "TELEFONO_1": "", "E_MAIL": None, "HABILITADO": True, "ID_GVA10": 6, "OTRO": "no se toca"}

# fichas de ejemplo de donde salen los ID de zona, provincia, IVA y tipo de documento
EJEMPLO = {"ID_GVA14": 700, "COD_GVA14": "OTRO", "ID_GVA05": 11, "ID_GVA18": 22, "ID_CATEGORIA_IVA": 1,
           "ID_TIPO_DOCUMENTO_GV": 26}
LISTADO = [{"ID_GVA14": 700, "COD_GVA14": "OTRO  ", "GVA05_CODIGO": "2", "GVA05_DESCRIPCION": "LABORATORIO",
            "GVA18_CODIGO": "02", "GVA18_DESCRIPCION": "BUENOS AIRES", "COD_CATEGORIA_IVA": "RI",
            "DESC_CATEGORIA_IVA": "Responsable inscripto", "COD_TIPO_DOCUMENTO_GV": 80, "DESC_TIPO_DOCUMENTO_GV": "C.U.I.T."},
           {"ID_GVA14": 660, "COD_GVA14": "SCIPIO"}]
TABLAS = {
    ec.PROCESO_VENDEDORES: [{"ID_GVA23": 1, "COD_GVA23": "1", "NOMBRE_VEN": "Bruno"},
                            {"ID_GVA23": 2, "COD_GVA23": "2", "NOMBRE_VEN": "Baja", "INHABILITA": True}],
    ec.PROCESO_CONDICIONES: [{"ID_GVA01": 10, "COND_VTA": 10, "DESC_COND": "CONTADO"}],
    procesos.LISTAS_PRECIOS: [{"ID_GVA10": 6, "NRO_DE_LIS": 4, "NOMBRE_LIS": "LISTA 4"}],
}


class Tango:
    def __init__(self, ignorar=False, rechazar=False, ficha=None):
        self.ficha, self.enviados, self.ignorar, self.rechazar = dict(ficha or FICHA), [], ignorar, rechazar
        self.creados = []

    def listar(self, proceso, vista=""):
        if proceso == procesos.CLIENTES:
            return [dict(x) for x in LISTADO] + [{"ID_GVA14": 900 + i, "COD_GVA14": r["COD_GVA14"]}
                                                  for i, r in enumerate(self.creados)]
        if proceso in TABLAS:
            return [dict(x) for x in TABLAS[proceso]]
        raise TangoError("Action not found")

    def obtener(self, proceso, id_):
        if id_ == 700:
            return dict(EJEMPLO)
        return dict(self.ficha) if id_ == self.ficha["ID_GVA14"] else None

    def actualizar(self, proceso, registro):
        if self.rechazar:
            raise TangoError("no")
        self.enviados.append(registro)
        if not self.ignorar:
            self.ficha = dict(registro)

    def crear(self, proceso, registro):
        if self.rechazar:
            raise TangoError("El campo EXPORTA es requerido")
        self.creados.append(dict(registro))
        return 1154


class Servicio:
    def olvidar(self, clave):
        pass


class TestEdicionClientes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = RegistroCambios(Path(self.tmp.name) / "c.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def editor(self, t=None):
        return EditorClientes(t or Tango(), Servicio(), self.reg)

    def test_campos_solo_los_que_trae_la_ficha(self):
        c = self.editor().campos(660)
        self.assertEqual([x["campo"] for x in c["campos"]],
                         ["RAZON_SOCI", "DOMICILIO", "TELEFONO_1", "E_MAIL", "HABILITADO", "ID_GVA10"])
        lista = c["campos"][-1]
        self.assertEqual((lista["solapa"], lista["valor"], lista["opciones"]), ("Comerciales", 6, [{"id": 6, "texto": "4 - LISTA 4"}]))

    def test_modifica_y_manda_la_ficha_entera(self):
        t = Tango()
        r = self.editor(t).modificar(660, {"DOMICILIO": " Calle  2 ", "E_MAIL": "a@b.com", "RAZON_SOCI": "AMG SCIPIONI"}, "yo")
        self.assertEqual(r["cambiados"], ["Domicilio", "E-mail"])
        self.assertEqual(t.enviados[0], {**FICHA, "DOMICILIO": "Calle 2", "E_MAIL": "a@b.com"})

    def test_sin_cambios_no_manda_nada(self):
        t = Tango()
        self.assertTrue(self.editor(t).modificar(660, {"DOMICILIO": "Calle 1"}, "yo")["sin_cambios"])
        self.assertEqual(t.enviados, [])

    def test_campo_no_permitido_y_vacio(self):
        e = self.editor()
        for cambios in ({"ID_GVA10": 3}, {"CUIT": "1"}, {"RAZON_SOCI": " "}, {"DOMICILIO": "x" * 31}, {"OTRO": "x"}):
            with self.assertRaises(PedidoInvalido):
                e.modificar(660, cambios, "yo")

    def test_tango_no_guardo(self):
        with self.assertRaisesRegex(TangoError, "no guardó: Domicilio"):
            self.editor(Tango(ignorar=True)).modificar(660, {"DOMICILIO": "Otra"}, "yo")
        with self.assertRaises(TangoError):
            self.editor(Tango(rechazar=True)).modificar(660, {"DOMICILIO": "Otra"}, "yo")

    def test_desplegable_copia_los_codigos_espejo(self):
        ficha = {**FICHA, "ID_GVA05": 1, "COD_GVA05": "1", "COD_ZONA": "1", "NRO_LISTA": 1, "COBRA_LUNES": "N", "PORC_DESC": 0.0}
        t = Tango(ficha=ficha)
        r = self.editor(t).modificar(660, {"ID_GVA05": 11, "ID_GVA10": 6, "COBRA_LUNES": True, "PORC_DESC": "5,5"}, "yo")
        self.assertEqual(r["cambiados"], ["Zona", "Cobranza: Lunes", "% de descuento"])
        enviado = t.enviados[0]
        self.assertEqual({k: enviado[k] for k in ("ID_GVA05", "COD_GVA05", "COD_ZONA", "COBRA_LUNES", "PORC_DESC")},
                         {"ID_GVA05": 11, "COD_GVA05": "2", "COD_ZONA": "2", "COBRA_LUNES": "S", "PORC_DESC": 5.5})

    def test_opciones(self):
        ops = self.editor().opciones()
        self.assertEqual(list(ops["vendedores"]), [1])                       # el inhabilitado no se ofrece
        self.assertEqual(ops["zonas"][11]["texto"], "2 - LABORATORIO")        # ID leido de la ficha de ejemplo
        self.assertEqual(ops["provincias"][22]["codigo"], "02")
        self.assertEqual(ops["iva"][1]["texto"], "Responsable inscripto")
        self.assertEqual(ops["documentos"][26]["numero"], 80)
        self.assertEqual(ops["transportes"], {})                             # la API no lo tiene: vacio, sin error

    def test_numero_fuera_de_rango(self):
        e = self.editor(Tango(ficha={**FICHA, "PORC_DESC": 0.0}))
        for v in ("150", "abc", "-1"):
            with self.assertRaises(PedidoInvalido):
                e.modificar(660, {"PORC_DESC": v}, "yo")

    # ------------------------------------------------------------ alta
    def test_plantilla_alta(self):
        p = {c["campo"]: c for c in self.editor().plantilla_alta()["campos"]}
        self.assertEqual(next(iter(p)), "COD_GVA14")
        self.assertTrue(all(p[k]["obligatorio"] for k in ec.ALTA_OBLIGATORIOS))
        self.assertEqual((p["ID_TIPO_DOCUMENTO_GV"]["valor"], p["ID_CATEGORIA_IVA"]["valor"]), (26, 1))   # CUIT, RI
        self.assertNotIn("HABILITADO", p)

    def test_crea_con_los_fijos_y_los_espejos(self):
        t = Tango()
        r = self.editor(t).crear({"COD_GVA14": " nuevo ", "RAZON_SOCI": "Nuevo SA", "CUIT": "20-1-6", "ID_GVA05": "11",
                                  "ID_GVA01": 10, "ID_GVA18": 22, "TELEFONO_2": "", "COBRA_MARTES": True}, "yo")
        self.assertEqual((r["id"], r["codigo"]), (1154, "NUEVO"))
        enviado = t.creados[0]
        for k, v in ec.ALTA_FIJOS.items():
            if k != "COBRA_MARTES":
                self.assertEqual(enviado[k], v, k)
        self.assertEqual({k: enviado[k] for k in ("COD_GVA14", "RAZON_SOCI", "ID_GVA05", "COD_GVA05", "COD_ZONA",
                                                  "ID_GVA01", "COND_VTA", "ID_GVA18", "COD_PROVIN", "ID_TIPO_DOCUMENTO_GV",
                                                  "TIPO_DOC", "ID_CATEGORIA_IVA", "COBRA_MARTES")},
                         {"COD_GVA14": "NUEVO", "RAZON_SOCI": "Nuevo SA", "ID_GVA05": 11, "COD_GVA05": "2", "COD_ZONA": "2",
                          "ID_GVA01": 10, "COND_VTA": 10, "ID_GVA18": 22, "COD_PROVIN": "02", "ID_TIPO_DOCUMENTO_GV": 26,
                          "TIPO_DOC": 80, "ID_CATEGORIA_IVA": 1, "COBRA_MARTES": "S"})
        self.assertNotIn("TELEFONO_2", enviado)                               # lo vacio no se manda

    def test_alta_rechazos(self):
        e = self.editor()
        base = {"COD_GVA14": "NUEVO", "RAZON_SOCI": "Nuevo SA", "ID_GVA05": 11, "ID_GVA01": 10}
        for datos in ({**base, "COD_GVA14": "OTRO"},           # codigo usado (el listado trae espacios)
                      {**base, "COD_GVA14": ""}, {**base, "COD_GVA14": "DEMASIADO"}, {**base, "COD_GVA14": "A B"},
                      {**base, "RAZON_SOCI": ""}, {k: v for k, v in base.items() if k != "ID_GVA05"},
                      {**base, "ID_GVA05": 99},                  # zona que no existe
                      {**base, "OTRO": "x"}, None):
            with self.assertRaises(PedidoInvalido, msg=str(datos)):
                e.crear(datos, "yo")

    def test_alta_error_de_tango(self):
        with self.assertRaisesRegex(TangoError, "no dejó crear el cliente NUEVO"):
            self.editor(Tango(rechazar=True)).crear({"COD_GVA14": "NUEVO", "RAZON_SOCI": "x", "ID_GVA05": 11, "ID_GVA01": 10}, "yo")


if __name__ == "__main__":
    unittest.main()
