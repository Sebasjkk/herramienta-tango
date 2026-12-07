"""Pruebas de la pantalla de Remitos (sin Tango ni base reales)."""
import unittest
from types import SimpleNamespace
from unittest import mock

from base_falsa import BaseFalsa
from herramienta_tango import base_tango, remitos
from herramienta_tango.sql_tango import ErrorSQL


def remito(i, numero, pedido=""):
    return SimpleNamespace(id=i, numero=numero, numero_corto=numero, fecha="2026-11-01", id_cliente=1,
                           codigo_cliente="C1", cliente="CLIENTE", estado="Normal", pedido=pedido)


class Servicio:
    def remitos(self, forzar=False):
        return [remito(1, "R0000800000110"), remito(2, "R0000800000111", pedido="0000000000037"),
                remito(3, "R0000800000112")], 0

    def pedidos(self, forzar=False):
        return [SimpleNamespace(id=24, numero="0000000000037", orden_compra_cliente="OC-555", estado=2)], 0


class TestVista(unittest.TestCase):
    def test_pedidos_desde_la_base(self):
        base = {"relacion": True, "remitos": {"R0000800000110": [{"id": 24, "numero": "0000000000037"}],
                                              "R0000800000111": [{"id": 24, "numero": "0000000000037"}]},
                "facturas": {"R0000800000110": [{"tipo": "Factura", "numero": "A 0003-00013009"}]}}
        with mock.patch.object(base_tango, "remitos_con_pedido", return_value=base):
            d, _ = remitos.vista(Servicio())
        r = {x["id"]: x for x in d["remitos"]}
        self.assertEqual(d["origen"], "base")
        self.assertEqual(r[1]["pedidos"][0]["orden_compra"], "OC-555")     # entrega parcial anterior: tambien con pedido
        self.assertEqual(r[2]["pedidos"][0]["numero"], "0000000000037")
        self.assertEqual(r[3]["pedidos"], [])
        self.assertEqual(r[1]["facturas"][0]["numero"], "A 0003-00013009")
        self.assertEqual(r[3]["facturas"], [])                              # sin facturar

    def test_sin_base_usa_el_ultimo_remito_y_avisa(self):
        with mock.patch.object(base_tango, "remitos_con_pedido", side_effect=base_tango.BaseNoDisponible("sin base.")):
            d, _ = remitos.vista(Servicio())
        r = {x["id"]: x for x in d["remitos"]}
        self.assertEqual(d["origen"], "ultimo_remito")
        self.assertIn("sin base", d["aviso"])
        self.assertEqual(r[1]["pedidos"], [])
        self.assertEqual(r[2]["pedidos"][0]["orden_compra"], "OC-555")


class TestBase(unittest.TestCase):
    def setUp(self):
        base_tango._cache.clear()
        for p in (mock.patch.object(base_tango.sys, "platform", "win32"),
                  mock.patch.object(base_tango, "es_servidor", return_value=True)):
            p.start(); self.addCleanup(p.stop)

    def test_remitos_con_pedido(self):
        b = BaseFalsa([("FROM REFERENCIA_REMITO", [{"N_COMP": "R0000800000110", "ID_PEDIDO": 24, "NRO_PEDIDO": "0000000000037"},
                                                   {"N_COMP": "R0000800000110", "ID_PEDIDO": 25, "NRO_PEDIDO": "0000000000038"}]),
                       ("FROM GVA107", [{"N_COMP": "R0000800000110", "T_COMP": "FAC", "N_FAC": "A0000300013009"}]),
                       ("FROM STA14", ErrorSQL("Invalid column name 'FECHA_ANU'"))])
        with b.parche():
            d = base_tango.remitos_con_pedido()
        self.assertIn("FROM GVA54 f", b.todo)
        self.assertEqual(d["anulados"], [])
        self.assertTrue(d["facturas_leidas"])
        self.assertEqual(len(d["remitos"]["R0000800000110"]), 2)
        self.assertEqual(d["facturas"]["R0000800000110"], [{"tipo": "Factura", "numero": "A 0003-00013009",
                                                             "t_comp": "FAC", "n_comp": "A0000300013009"}])

    def test_renglones_con_partidas_y_una_sola_fila(self):
        cols = [{"t": "STA20", "c": "ID_STA14"}, {"t": "STA20", "c": "N_PARTIDA"}, {"t": "STA08", "c": "N_PARTIDA"}] + \
               [{"t": "STA09", "c": c} for c in ("N_PARTIDA", "NCOMP_IN_S", "TCOMP_IN_S", "COD_ARTICU", "CANTIDAD")]
        b = BaseFalsa([("INFORMATION_SCHEMA", cols),
                       ("FROM STA09 x", [{"COD_ARTICU": "PA0007", "N_PARTIDA": "715", "CANTIDAD": 211.36},
                                         {"COD_ARTICU": "PA0007", "N_PARTIDA": "716", "CANTIDAD": 38.64}]),
                       ("FROM STA20 r", [{"COD_ARTICU": "PA0007", "DESCRIPCION": "POLVO", "CANTIDAD": 250, "TIPO_MOV": "S"}])])
        with b.parche():
            d = base_tango.renglones_remito(40)
        self.assertIn("JOIN STA14 c ON c.ID_STA14 = r.ID_STA14", b.sqls[1])
        self.assertIn("c.ID_STA14 = 40", b.sqls[2])
        self.assertEqual(d["renglones"][0]["cantidad"], 250)
        self.assertEqual([p["partida"] for p in d["renglones"][0]["partidas"]], ["715", "716"])
        self.assertTrue(d["partidas_leidas"])

    def test_id_solo_entero(self):
        with self.assertRaises(ValueError):
            base_tango.renglones_remito("40; DROP TABLE STA14")


if __name__ == "__main__":
    unittest.main()


class TestDiagnostico(unittest.TestCase):
    def test_parte_del_ultimo_remito_de_un_pedido(self):
        with mock.patch.object(base_tango, "diag_pedido_remito", return_value={"coincidencias": []}) as d:
            r = remitos.diagnostico(Servicio())
        d.assert_called_once_with(24, 2)
        self.assertEqual(r["par"]["remito"], "R0000800000111")

    def test_busca_el_pedido_en_todas_las_columnas(self):
        b = BaseFalsa([("FROM GVA21 WHERE", [{"NRO_PEDIDO": " 0000000000037"}]),
                       ("FROM STA14 WHERE", [{"ID_STA14": 2}]),
                       ("INFORMATION_SCHEMA", [{"t": "GVA106", "c": "NRO_PEDIDO", "tipo": "varchar"},
                                               {"t": "STA20", "c": "ID_GVA21", "tipo": "int"},
                                               {"t": "STA20", "c": "OTRO", "tipo": "int"},
                                               {"t": "X", "c": "NRO_PEDI", "tipo": "char"}]),
                       ("COUNT(*) AS n FROM [GVA106]", [{"n": 3}]),
                       ("FROM [X]", ErrorSQL("Invalid object name 'X'")),
                       ("COUNT(*)", [{"n": 0}])])
        with mock.patch.object(base_tango.sys, "platform", "win32"), b.parche():
            d = base_tango._diag_pedido_remito_local(24, 2)
        self.assertIn("([NRO_PEDIDO] = ' 0000000000037' OR (LEN(RTRIM([NRO_PEDIDO])) > 0 AND RTRIM([NRO_PEDIDO]) LIKE '%00000037'))", b.todo)
        self.assertIn("FROM [STA20] WHERE [ID_GVA21] = 24", b.todo)
        self.assertNotIn("[OTRO]", b.todo)
        c = {x["tabla"]: x for x in d["coincidencias"]}
        self.assertEqual(c["GVA106"]["filas"], 3)
        self.assertIn("error", c["X"])


class TestPosibleFactura(unittest.TestCase):
    def test_facturado_segun_tango_y_posible_factura(self):
        base = {"relacion": True, "remitos": {}, "facturas_leidas": True,
                "facturas": {"R0000800000110": [{"tipo": "Factura", "numero": "A 0003-00013009"}]},
                "estado_f": ["R0000800000111"],
                "posibles": {"R0000800000112": [{"tipo": "Factura", "numero": "A 0003-00013004", "n_comp": "A0000300013004",
                                                 "t_comp": "FAC", "fecha": "2026-11-16", "sin_entregar": True}]}}
        with mock.patch.object(base_tango, "remitos_con_pedido", return_value=base):
            d, _ = remitos.vista(Servicio())
        r = {x["id"]: x for x in d["remitos"]}
        self.assertFalse(r[1]["sin_facturar"])                       # factura vinculada
        self.assertTrue(r[2]["facturado_segun_tango"])                # estado F, sin factura encontrada
        self.assertFalse(r[2]["sin_facturar"])
        self.assertTrue(r[3]["sin_facturar"])
        self.assertEqual(r[3]["posibles_facturas"][0]["numero"], "A 0003-00013004")

    def test_lee_posibles_de_la_base(self):
        b = BaseFalsa([("ESTADO_MOV = 'F'", [{"N_COMP": "R0000800000598"}]),
                       ("JOIN GVA12 f", [{"N_COMP": "R0000800000596", "T_COMP": "FAC", "N_FAC": "A0000300013004",
                                          "FECHA": "2026-11-16", "ESTADO_STK": "P"}])])
        base_tango._cache.clear()
        with mock.patch.object(base_tango.sys, "platform", "win32"), mock.patch.object(base_tango, "es_servidor", return_value=True), \
             b.parche():
            d = base_tango.remitos_con_pedido()
        self.assertIn("ABS(f.IMPORTE_GR - c.IMPORTE_TOTAL_CON_IMPUESTOS) <= 1", b.todo)
        self.assertEqual(d["estado_f"], ["R0000800000598"])
        self.assertEqual(d["posibles"]["R0000800000596"][0]["numero"], "A 0003-00013004")
        self.assertTrue(d["posibles"]["R0000800000596"][0]["sin_entregar"])


class TestAnulados(unittest.TestCase):
    def test_suma_los_anulados_que_no_trae_tango(self):
        base = {"relacion": True, "remitos": {}, "facturas": {}, "facturas_leidas": True, "estado_f": [], "posibles": {},
                "anulados": [{"id": 40, "numero": "R0000800000500", "fecha": "2026-10-01", "fecha_anulacion": "2026-10-02",
                              "usuario_anulacion": "SUPERVISOR", "codigo_cliente": "C9", "id_cliente": 9, "cliente": "ANULADO SA"},
                             {"id": 3, "numero": "R0000800000112", "fecha": "2026-11-01", "fecha_anulacion": "2026-11-02",
                              "usuario_anulacion": "", "codigo_cliente": "C1", "id_cliente": 1, "cliente": "CLIENTE"}]}
        with mock.patch.object(base_tango, "remitos_con_pedido", return_value=base):
            d, _ = remitos.vista(Servicio())
        r = {x["numero"]: x for x in d["remitos"]}
        self.assertEqual(len(d["remitos"]), 4)                       # 3 de Tango + 1 anulado que no venia
        self.assertTrue(r["R0000800000500"]["anulado"])
        self.assertEqual(r["R0000800000500"]["numero_corto"], "R 00008-00000500")
        self.assertTrue(r["R0000800000112"]["anulado"])              # venia en la lista: se marca
        self.assertFalse(r["R0000800000112"]["sin_facturar"])         # un anulado nunca figura sin facturar
        self.assertFalse(r["R0000800000110"]["anulado"])


class TestDiagFactura(unittest.TestCase):
    def test_busca_el_remito_en_otras_tablas(self):
        b = BaseFalsa([("FROM STA14 WHERE", [{"N_COMP": "R0000800000596", "NCOMP_IN_S": "00012", "TCOMP_IN_S": "RV",
                                              "COD_PRO_CL": "O'NEIL", "FECHA_MOV": "2026-11-10"}]),
                       ("INFORMATION_SCHEMA", [{"t": "GVA107", "c": "NCOMP_IN_S"}, {"t": "GVA107", "c": "TCOMP_IN_S"},
                                               {"t": "GVA55", "c": "N_COMP"}]),
                       ("COUNT(*) AS n FROM [GVA107]", [{"n": 1}]),
                       ("COUNT(*)", [{"n": 0}])])
        with mock.patch.object(base_tango.sys, "platform", "win32"), b.parche():
            d = base_tango._diag_factura_remito_local(32004)
        self.assertIn("FROM [GVA107] WHERE [NCOMP_IN_S] COLLATE DATABASE_DEFAULT = '00012' AND [TCOMP_IN_S] COLLATE DATABASE_DEFAULT = 'RV'", b.todo)
        self.assertIn("FROM [GVA55] WHERE [N_COMP] COLLATE DATABASE_DEFAULT = 'R0000800000596'", b.todo)
        self.assertIn("COD_CLIENT = 'O''NEIL'", b.todo)
        self.assertEqual([x["tabla"] for x in d["coincidencias"]], ["GVA107"])

    def test_desde_otra_pc(self):
        with mock.patch.object(base_tango, "es_servidor", return_value=False), \
             mock.patch.object(base_tango, "_remoto", return_value={}) as r:
            base_tango.diag_factura_remito(32004)
        r.assert_called_once_with("diag_factura_remito", {"remito": 32004}, tiempo=260)


class TestPdf(unittest.TestCase):
    def test_prueba_procesos_y_recuerda_el_que_anduvo(self):
        from herramienta_tango.tango import servicio as sv
        from herramienta_tango.tango.cliente import TangoError
        llamadas = []
        def pdf(proceso, id_registro):
            llamadas.append(proceso)
            if proceso != 19845:
                raise TangoError("no")
            return "f.pdf", b"%PDF"
        s = sv.ServicioTango.__new__(sv.ServicioTango)
        s._cliente = SimpleNamespace(pdf=pdf)
        s._proceso_pdf = {}
        self.assertEqual(s.pdf_pedido(26), ("f.pdf", b"%PDF"))
        self.assertEqual(llamadas, [19845])
        with self.assertRaisesRegex(TangoError, "Ficha Live"):
            s.pdf_factura(73653)
        llamadas.clear()
        s.pdf_pedido(27)
        self.assertEqual(llamadas, [19845])
