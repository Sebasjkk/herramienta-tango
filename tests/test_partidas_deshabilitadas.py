"""Partidas marcadas "Deshabilitada" (campo adicional CA_DESHABILITADA del proceso 3457 de Tango):
los saldos las traen marcadas para que las pantallas no las muestren."""

import unittest

from herramienta_tango.tango import TangoError, procesos
from herramienta_tango.tango.servicio import ServicioTango

SALDOS = [
    {"ID_STA08": 10, "COD_ARTICULO": "3000201", "PARTIDA": "A1", "SALDO_CONTROL_STOCK": -750},
    {"ID_STA08": 11, "COD_ARTICULO": "3000201", "PARTIDA": "A2", "SALDO_CONTROL_STOCK": 900},
]


class Cliente:
    def __init__(self, partidas=None, falla=False):
        self.partidas, self.falla = partidas or [], falla

    def consulta_live(self, proceso, *args):
        assert proceso == procesos.LIVE_SALDOS_POR_PARTIDA
        return [dict(x) for x in SALDOS]

    def listar(self, proceso, vista=""):
        assert proceso == procesos.PARTIDAS
        if self.falla:
            raise TangoError("Action not found")
        return self.partidas


class TestPartidasDeshabilitadas(unittest.TestCase):
    def saldos(self, cliente):
        return {s.partida: s for s in ServicioTango(cliente).saldos_por_partida()[0]}

    def test_marca_las_deshabilitadas(self):
        s = self.saldos(Cliente([{"ID_STA08": 10, "CA_DESHABILITADA": "S"}, {"ID_STA08": 11, "CA_DESHABILITADA": "N"}]))
        self.assertTrue(s["A1"].deshabilitada)
        self.assertFalse(s["A2"].deshabilitada)
        self.assertEqual(s["A1"].saldo, -750)          # el saldo no cambia: solo se marca

    def test_sin_campo_o_sin_tango_no_marca_nada(self):
        for c in (Cliente([{"ID_STA08": 10}]), Cliente(falla=True)):
            self.assertFalse(any(x.deshabilitada for x in self.saldos(c).values()))


if __name__ == "__main__":
    unittest.main()
