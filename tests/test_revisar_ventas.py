"""Para revisar en ventas: remitos ya facturados que siguen pendientes, remitos sin facturar y pedidos sin entregar."""
import datetime
import unittest
from unittest import mock

from herramienta_tango import base_tango, revisar_ventas

HOY = datetime.date(2026, 12, 17)


def rem(n, cli, fecha, cod, cant, pend=None, id_=1):
    return {"ID": id_, "N_COMP": n, "COD_CLIENT": cli, "FECHA": fecha + "T00:00:00", "COD_ARTICU": cod, "CANTIDAD": cant,
            "PEND": cant if pend is None else pend, "NOMBRE": cli + " SA", "DESCRIPCIO": "ART " + cod}


def fac(n, cli, fecha, cod, cant, **extra):
    return dict({"N_COMP": n, "COD_CLIENT": cli, "FECHA": fecha, "COD_ARTICU": cod, "CANTIDAD": cant, "ESTADO": "PEN"}, **extra)


def ped(id_, cli, fecha, cod, cant, falta, n_remito=""):
    return {"ID": id_, "NRO_PEDIDO": f"{id_:013d}", "COD_CLIENT": cli, "FECHA": fecha, "ENTREGA": fecha, "N_REMITO": n_remito,
            "COD_ARTICU": cod, "CANTIDAD": cant, "FALTA": falta, "NOMBRE": cli + " SA", "DESCRIPCIO": "ART " + cod}


class TestRevisarVentas(unittest.TestCase):
    def test_remito_ya_facturado(self):
        # El 631 de GERBAU se facturo en la A 13033 sin aplicar el remito: mismos articulos y cantidades
        datos = {"remitos": [rem("R0000800000631", "GERBAU", "2026-12-16", "1041051", 4.54, id_=900),
                             rem("R0000800000631", "GERBAU", "2026-12-16", "3112012", 15, id_=900),
                             rem("R0000800000630", "METALU", "2026-12-16", "1000022", 2, id_=899)],
                 "facturas": [fac("A0000300013033", "GERBAU", "2026-12-16", "3112012", 15),
                              fac("A0000300013033", "GERBAU", "2026-12-16", "1041051", 4.54),
                              fac("A0000300013035", "SUL", "2026-12-17", "1000022", 2)],      # otro cliente: no cuenta
                 "remitos_viejos": [{"N": 5677}]}
        d = revisar_ventas.armar(datos, HOY)
        self.assertEqual([(r["numero_lindo"], r["factura_lindo"], r["id"]) for r in d["ya_facturados"]],
                         [("R 00008-00000631", "A 00003-00013033", 900)])
        self.assertEqual([(r["numero"], r["dias"]) for r in d["remitos_sin_facturar"]], [("R0000800000630", 1)])
        self.assertEqual(d["remitos_de_arrastre"], 5677)

    def test_una_factura_para_un_solo_remito(self):
        # Dos remitos iguales y una sola factura: se asigna al mas cercano en fecha y el otro sigue sin facturar
        datos = {"remitos": [rem("R1", "C", "2026-12-01", "A", 1), rem("R2", "C", "2026-12-10", "A", 1)],
                 "facturas": [fac("F1", "C", "2026-12-11", "A", 1)]}
        d = revisar_ventas.armar(datos, HOY)
        self.assertEqual([(r["numero"], r["factura"]) for r in d["ya_facturados"]], [("R2", "F1")])
        self.assertEqual([r["numero"] for r in d["remitos_sin_facturar"]], ["R1"])

    def test_factura_anterior_o_anulada_no_cuenta(self):
        datos = {"remitos": [rem("R1", "C", "2026-12-10", "A", 1)],
                 "facturas": [fac("F0", "C", "2026-12-09", "A", 1), fac("F1", "C", "2026-12-12", "A", 1, FECHA_ANU="2026-12-13")]}
        d = revisar_ventas.armar(datos, HOY)
        self.assertEqual(d["ya_facturados"], [])
        self.assertEqual(len(d["remitos_sin_facturar"]), 1)

    def test_remito_sin_nada_pendiente_no_aparece(self):
        d = revisar_ventas.armar({"remitos": [rem("R1", "C", "2026-12-10", "A", 1, pend=0)]}, HOY)
        self.assertEqual((d["ya_facturados"], d["remitos_sin_facturar"]), ([], []))

    def test_pedido_que_parece_entregado_en_otro_remito(self):
        # Pedido 57 de SCIPIO: lo que falta coincide con el remito 634, que no tiene el pedido aplicado
        datos = {"pedidos": [ped(44, "SCIPIO", "2026-12-17", "9000709", 30, 30), ped(44, "SCIPIO", "2026-12-17", "1056118", 2, 2),
                             ped(30, "SCIPIO", "2026-11-30", "1041051", 5, 5), ped(31, "X", "2026-12-01", "A", 5, 0)],
                 "remitos_todos": [{"N_COMP": "R0000800000634", "COD_CLIENT": "SCIPIO", "FECHA": "2026-12-17", "COD_ARTICU": "1056118", "CANTIDAD": 2},
                                   {"N_COMP": "R0000800000634", "COD_CLIENT": "SCIPIO", "FECHA": "2026-12-17", "COD_ARTICU": "9000709", "CANTIDAD": 30}]}
        d = revisar_ventas.armar(datos, HOY)
        p = {x["id"]: x for x in d["pedidos_sin_entregar"]}
        self.assertEqual(sorted(p), [30, 44])                     # el 31 no tiene nada por entregar
        self.assertEqual((p[44]["parece_entregado_en"], p[44]["numero_lindo"]), ("R 00008-00000634", "44"))
        self.assertIsNone(p[30]["parece_entregado_en"])
        self.assertEqual(p[30]["dias"], 17)
        self.assertEqual(d["pedidos_sin_entregar"][0]["id"], 30)  # el mas viejo primero

    def test_error_de_una_parte(self):
        d = revisar_ventas.armar({"remitos": [], "facturas": [], "facturas_error": "Invalid column name"}, HOY)
        self.assertEqual(d["avisos"], ["No se pudo leer facturas: Invalid column name"])

    def test_sql_sigue_si_falla_una_consulta(self):
        def q(texto):
            if "GVA12" in texto:
                raise RuntimeError("sin permiso")
            return []
        d = revisar_ventas.sql(q)
        self.assertEqual((d["facturas"], d["facturas_error"], d["pedidos"]), ([], "sin permiso", []))

    def test_consultas_solo_leen(self):
        textos = []
        revisar_ventas.sql(lambda t: textos.append(t) or [])
        self.assertEqual(len(textos), 5)
        for t in textos:
            self.assertTrue(t.lstrip().upper().startswith("SELECT"), t)
            for palabra in ("INSERT", "UPDATE ", "DELETE", "EXEC", ";"):
                self.assertNotIn(palabra, t.upper())

    def test_demo_y_otra_pc(self):
        with mock.patch.object(base_tango, "_es_demo", return_value=True):
            self.assertEqual(base_tango.revisar_ventas()["ya_facturados"], [])
        with mock.patch.object(base_tango, "_es_demo", return_value=False), \
             mock.patch.object(base_tango, "es_servidor", return_value=False), \
             mock.patch.object(base_tango, "_remoto", return_value={"ok": 1}) as remoto:
            base_tango.revisar_ventas(forzar=True)
            base_tango.cambios_base()
        self.assertEqual(remoto.call_args_list, [mock.call("revisar_ventas", {"refrescar": "1"}), mock.call("cambios_base", {})])


if __name__ == "__main__":
    unittest.main()
