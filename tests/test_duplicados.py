import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from herramienta_tango import duplicados
from herramienta_tango.precios import PedidoInvalido
from herramienta_tango.tango.modelos import Articulo


def art(codigo, desc, perfil="A", id_=None):
    return {"codigo": codigo, "descripcion": desc, "perfil": perfil, "id": id_}


class TestAgrupar(unittest.TestCase):
    def test_codigo_con_ceros_y_misma_descripcion(self):
        grupos = duplicados.agrupar([
            art("03000200", "Alambre de Zinc Z100 2.00mm"), art("3000200", "ZINC 2.00mm"),
            art("1000100", "O-Ring .864"), art("1000101", "o ring 864"),
            art("1000102", "Otra cosa"), art("0001000102", "x", perfil="N"),     # inhabilitado: no cuenta
            art("5", "AB"), art("6", "ab"),                                     # descripcion demasiado corta
        ])
        self.assertEqual([[a["codigo"] for a in g["articulos"]] for g in grupos],
                         [["1000100", "1000101"], ["3000200", "03000200"]])
        self.assertEqual(grupos[0]["motivos"], ["descripcion"])
        self.assertEqual(grupos[1]["motivos"], ["codigo"])

    def test_descripcion_no_usar(self):
        self.assertEqual(duplicados.descripcion_no_usar("ZINC 2.00mm"), "NO USAR ZINC 2.00mm")
        self.assertEqual(len(duplicados.descripcion_no_usar("Alambre de Zinc Z100 2.00mm")), 30)
        self.assertEqual(duplicados.descripcion_no_usar("NO USAR ZINC"), "NO USAR ZINC")


class ClienteFalso:
    def __init__(self, registros):
        self.registros = registros
        self.actualizados = []

    def obtener(self, proceso, id_):
        r = self.registros.get(id_)
        return dict(r) if r else None

    def actualizar(self, proceso, registro):
        self.actualizados.append(registro)
        self.registros[registro["ID_STA11"]] = dict(registro)


class ServicioFalso:
    def __init__(self, cliente, stock=None):
        self._cliente = cliente
        self.stock = stock or {}

    def articulos(self, forzar=False):
        return [Articulo.desde_tango(r) for r in self._cliente.registros.values()], 0

    def saldos_por_articulo(self, forzar=False):
        return [NS(codigo_articulo=k, saldo=v) for k, v in self.stock.items()], 0

    def precios(self, forzar=False):
        return [NS(codigo_articulo="3000200", lista="SCIPIO")], 0

    def olvidar(self, clave):
        pass


def registros():
    return {1: {"ID_STA11": 1, "COD_STA11": "03000200", "DESCRIPCIO": "Alambre de Zinc Z100 2.00mm", "DESC_ADIC": "",
                "PERFIL": "A", "OTRO": 5},
            2: {"ID_STA11": 2, "COD_STA11": "3000200", "DESCRIPCIO": "ZINC 2.00mm", "DESC_ADIC": "rollo", "PERFIL": "A", "OTRO": 7}}


class TestDeshabilitar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = duplicados.Registro(Path(self.tmp.name) / "d.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_deshabilita_y_vuelve_a_habilitar(self):
        cli = ClienteFalso(registros())
        s = ServicioFalso(cli)
        r = duplicados.deshabilitar(s, 2, "03000200", "Ana", self.reg)
        self.assertEqual(r["descripcion"], "NO USAR ZINC 2.00mm")
        enviado = cli.actualizados[-1]
        self.assertEqual((enviado["PERFIL"], enviado["DESC_ADIC"], enviado["OTRO"]), ("N", "USAR 03000200", 7))
        self.assertEqual([x["codigo"] for x in self.reg.ultimos()], ["3000200"])
        with self.assertRaises(PedidoInvalido):
            duplicados.deshabilitar(s, 2, "03000200", "Ana", self.reg)          # ya esta
        # ya no aparece como duplicado
        self.assertEqual(duplicados.agrupar([{"codigo": a.codigo, "descripcion": a.descripcion, "perfil": a.perfil}
                                             for a in s.articulos()[0]]), [])
        duplicados.habilitar(s, 2, "Ana", self.reg)
        self.assertEqual({k: cli.registros[2][k] for k in ("PERFIL", "DESCRIPCIO", "DESC_ADIC")},
                         {"PERFIL": "A", "DESCRIPCIO": "ZINC 2.00mm", "DESC_ADIC": "rollo"})
        self.assertEqual(self.reg.ultimos(), [])
        with self.assertRaises(PedidoInvalido):
            duplicados.habilitar(s, 2, "Ana", self.reg)

    def test_no_deshabilita_con_stock_ni_contra_si_mismo(self):
        cli = ClienteFalso(registros())
        with self.assertRaises(PedidoInvalido):
            duplicados.deshabilitar(ServicioFalso(cli, {"3000200": 750}), 2, "03000200", "Ana", self.reg)
        with self.assertRaises(PedidoInvalido):
            duplicados.deshabilitar(ServicioFalso(cli), 2, "3000200", "Ana", self.reg)
        with self.assertRaises(PedidoInvalido):
            duplicados.deshabilitar(ServicioFalso(cli), 2, "NOEXISTE", "Ana", self.reg)
        self.assertEqual(cli.actualizados, [])

    def test_si_tango_no_lo_deja_inhabilitado_avisa(self):
        cli = ClienteFalso(registros())
        cli.actualizar = lambda p, r: cli.actualizados.append(r)              # no graba nada
        with self.assertRaises(PedidoInvalido):
            duplicados.deshabilitar(ServicioFalso(cli), 2, "03000200", "Ana", self.reg)
        self.assertEqual(self.reg.ultimos(), [])

    def test_buscar(self):
        cli = ClienteFalso(registros())
        orig = duplicados.registro
        duplicados.registro = lambda: self.reg
        try:
            with mock.patch("herramienta_tango.base_tango.ultimos_movimientos", return_value={}):
                d, _ = duplicados.buscar(ServicioFalso(cli, {"3000200": 0}))
        finally:
            duplicados.registro = orig
        self.assertEqual(len(d["grupos"]), 1)
        self.assertEqual([a["listas"] for a in d["grupos"][0]["articulos"]], [["SCIPIO"], []])


if __name__ == "__main__":
    unittest.main()
